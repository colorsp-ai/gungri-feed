"""한국관광공사 두루누비 정보 서비스(공공데이터포털 15101974) → 궁리 '길' 피드(GUNGRI_TRAILS_V1).
코리아둘레길 등 걷기길의 코스 정보와 GPX 경로(지도에 그릴 선)를 받아 가볍게 줄여 저장합니다.
사용:  DURUNUBI_KEY=발급키 python -m collector.durunubi --out feed        (실제 호출)
       python -m collector.durunubi --mock --out feed                      (키 없이 시험)
       DURUNUBI_KEY=... python -m collector.durunubi --probe               (응답 항목 이름 확인 — 처음 1회 권장)
※ 호출 주소·항목 이름이 포털 명세와 다르면 config.json 의 durunubi 항목으로 바꿀 수 있습니다.
※ 키는 TourAPI 와 별개로 '두루누비 정보 서비스' 활용신청을 해야 합니다."""
import argparse, datetime, json, math, os, re, sys, time, urllib.parse, urllib.request
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
KST = datetime.timezone(datetime.timedelta(hours=9))
BASE = 'https://apis.data.go.kr/B551011/Durunubi'
DEF = {'courseOp': '/courseList', 'routeOp': '/routeList', 'brdDiv': ['DNWW'], 'rows': 100, 'maxPages': 8,
       'maxGpxPerRun': 400, 'maxPoints': 140, 'gpxSleep': 0.2}
# 응답 항목 이름이 명세와 조금 달라도 읽도록 후보를 둔다
T = {'id': ['crsIdx', 'courseIdx', 'id'], 'name': ['crsKorNm', 'crsName', 'courseName', 'name'],
     'route': ['routeIdx', 'routeId'], 'km': ['crsDstnc', 'distance', 'crsDistance'],
     'min': ['crsTotlRqrmHour', 'crsTotlRqrmMin', 'reqTime', 'totalTime'], 'level': ['crsLevel', 'level'],
     'summary': ['crsSummary', 'summary'], 'body': ['crsContents', 'contents', 'crsTourInfo'],
     'sigun': ['sigun', 'sigunguNm', 'areaNm'], 'gpx': ['gpxpath', 'gpxPath', 'gpx'],
     'mod': ['modifiedtime', 'modifiedTime', 'updatedAt'], 'cycle': ['crsCycle', 'cycle']}
LEVEL = {'1': '쉬움', '2': '보통', '3': '어려움', '하': '쉬움', '중': '보통', '상': '어려움'}


class DurunubiError(Exception):
    pass


def load_cfg():
    try:
        c = json.load(open(os.path.join(HERE, 'config.json'), encoding='utf-8'))
    except Exception:
        c = {}
    return {**DEF, **c.get('durunubi', {})}


def pick(d, names, default=''):
    for n in names:
        v = d.get(n)
        if v not in (None, ''):
            return v
    return default


def fnum(v):
    try:
        return float(str(v).replace(',', '').strip())
    except Exception:
        return None


def minutes(v):
    """두루누비 소요시간은 분 단위 숫자이거나 '2시간 30분' 글자로 올 수 있다."""
    if v in (None, ''):
        return None
    s = str(v).strip()
    if re.fullmatch(r'\d+(\.\d+)?', s):
        x = float(s)
        return int(x) if x > 12 else int(x * 60)   # 12 이하는 '시간' 단위로 본다
    t = 0; ok = False
    h = re.search(r'(\d+(?:\.\d+)?)\s*시간', s); m = re.search(r'(\d+)\s*분', s)
    if h: t += float(h.group(1)) * 60; ok = True
    if m: t += int(m.group(1)); ok = True
    return int(t) if ok and t > 0 else None


# ---------------------------------------------------------------- transport
def http_get(url):
    req = urllib.request.Request(url, headers={'User-Agent': 'GUNGRI-collector/1.0'})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode('utf-8', 'replace')


def api_url(key, op, params):
    q = {'MobileOS': 'ETC', 'MobileApp': 'GUNGRI', '_type': 'json'}
    q.update({k: v for k, v in params.items() if v not in (None, '')})
    k = key.strip(); k = k if '%' in k else urllib.parse.quote(k, safe='')
    return f'{BASE}{op}?serviceKey={k}&{urllib.parse.urlencode(q)}'


def parse_items(txt):
    t = (txt or '').strip()
    if t.startswith('<'):   # 키 미등록·한도 초과 등은 XML 로 온다
        try:
            r = ET.fromstring(t)
            msg = ' / '.join(x.text or '' for x in r.iter() if x.tag.split('}')[-1] in ('returnAuthMsg', 'errMsg', 'resultMsg', 'returnReasonCode'))
        except ET.ParseError:
            msg = t[:120]
        raise DurunubiError('포털 오류: ' + msg)
    try:
        j = json.loads(t)
    except ValueError:
        raise DurunubiError('JSON 이 아닌 응답: ' + t[:120])
    body = (j.get('response') or j).get('body') or {}
    hdr = (j.get('response') or {}).get('header') or {}
    code = str(hdr.get('resultCode', '0000'))
    if code not in ('0000', '00'):
        raise DurunubiError(f'resultCode {code} {hdr.get("resultMsg", "")}')
    items = body.get('items') or {}
    it = items.get('item') if isinstance(items, dict) else items
    if it is None or it == '':
        return [], int(body.get('totalCount') or 0)
    if isinstance(it, dict):
        it = [it]
    return it, int(body.get('totalCount') or len(it))


# ---------------------------------------------------------------- GPX
def haversine(a, b):
    R = 6371.0088
    p1, p2 = math.radians(a[0]), math.radians(b[0])
    dl = math.radians(b[1] - a[1]); dp = p2 - p1
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * R * math.asin(math.sqrt(h))


def gpx_points(txt):
    pts = []
    for m in re.finditer(r'<(?:trkpt|rtept)\b([^>]*)>', txt):
        a = m.group(1)
        la = re.search(r'lat\s*=\s*["\']([-\d.]+)', a); lo = re.search(r'lon\s*=\s*["\']([-\d.]+)', a)
        if la and lo:
            y, x = float(la.group(1)), float(lo.group(1))
            if 32 < y < 39.5 and 123 < x < 133:
                pts.append((y, x))
    return pts


def simplify(pts, n):
    """Douglas–Peucker 로 점 수를 n 개 이하로 줄인다(허용 오차를 키워 가며)."""
    if len(pts) <= n:
        return pts
    def dp(p, eps):
        if len(p) < 3: return p
        a, b = p[0], p[-1]; ax, ay, bx, by = a[1], a[0], b[1], b[0]
        dx, dy = bx - ax, by - ay; L = dx * dx + dy * dy
        best, bi = -1, 0
        for i in range(1, len(p) - 1):
            x, y = p[i][1], p[i][0]
            d = math.hypot(x - ax, y - ay) if L == 0 else abs(dy * x - dx * y + bx * ay - by * ax) / math.sqrt(L)
            if d > best: best, bi = d, i
        if best <= eps: return [a, b]
        l = dp(p[:bi + 1], eps); r = dp(p[bi:], eps)
        return l[:-1] + r
    eps = 1e-5
    out = pts
    for _ in range(14):
        out = dp(pts, eps)
        if len(out) <= n: break
        eps *= 1.8
    return out


def length_km(pts):
    return sum(haversine(pts[i], pts[i + 1]) for i in range(len(pts) - 1))


# ---------------------------------------------------------------- 수집
def collect(key, cfg, fetch=http_get, now=None, state=None, log=print):
    state = state if state is not None else {}
    calls = 0; courses = []
    routes = {}
    try:   # 노선 이름(남파랑길 등) — 실패해도 코스 수집은 계속
        its, _ = parse_items(fetch(api_url(key, cfg['routeOp'], {'numOfRows': 100, 'pageNo': 1}))); calls += 1
        for r in its:
            routes[str(pick(r, T['route']))] = pick(r, ['routeNm', 'routeName', 'crsKorNm'])
    except DurunubiError as e:
        log('노선 목록 건너뜀: ' + str(e))
    for brd in cfg['brdDiv']:
        for page in range(1, cfg['maxPages'] + 1):
            its, total = parse_items(fetch(api_url(key, cfg['courseOp'], {'numOfRows': cfg['rows'], 'pageNo': page, 'brdDiv': brd}))); calls += 1
            courses += [dict(i, _brd=brd) for i in its]
            if page * cfg['rows'] >= total or not its: break
    log(f'코스 {len(courses)}개 · API 호출 {calls}건')
    out = []; gpx_done = 0; nogpx = 0; seen = set()
    for c in courses:
        cid = str(pick(c, T['id']))
        if not cid or cid in seen: continue
        seen.add(cid)
        mod = str(pick(c, T['mod']))
        prev = state.get(cid, {})
        rec = {'id': 'DN-' + cid, 'n': str(pick(c, T['name'])).strip(), 'route': routes.get(str(pick(c, T['route'])), ''),
               'sigun': str(pick(c, T['sigun'])).strip(), 'km': fnum(pick(c, T['km'])), 'min': minutes(pick(c, T['min'])),
               'level': LEVEL.get(str(pick(c, T['level'])).strip(), str(pick(c, T['level'])).strip()),
               'summary': re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', str(pick(c, T['summary'])))).strip()[:200],
               'cycle': str(pick(c, T['cycle'])).strip(), 'gpx': str(pick(c, T['gpx'])).strip(), 'mod': mod,
               'src': '한국관광공사 두루누비'}
        if prev.get('mod') == mod and prev.get('line') and mod:
            rec.update({k: prev[k] for k in ('start', 'end', 'line', 'gkm') if k in prev})
        elif rec['gpx'] and gpx_done < cfg['maxGpxPerRun']:
            try:
                pts = gpx_points(fetch(rec['gpx'])); gpx_done += 1
                if cfg.get('gpxSleep'): time.sleep(cfg['gpxSleep'])
                if len(pts) >= 2:
                    line = simplify(pts, cfg['maxPoints'])
                    rec['start'] = [round(pts[0][0], 5), round(pts[0][1], 5)]; rec['end'] = [round(pts[-1][0], 5), round(pts[-1][1], 5)]
                    rec['line'] = [[round(y, 5), round(x, 5)] for y, x in line]; rec['gkm'] = round(length_km(pts), 1)
                else:
                    nogpx += 1
            except Exception as e:
                nogpx += 1; log(f'GPX 실패 {cid}: {str(e)[:60]}')
        # 오류 점검: 입력된 거리와 GPX 로 잰 거리가 크게 다르면 표시
        fl = []
        if rec['km'] and rec.get('gkm') and abs(rec['km'] - rec['gkm']) / max(rec['km'], 0.1) > 0.35: fl.append('거리 불일치(GPX 기준 %.1fkm)' % rec['gkm'])
        if rec['km'] and rec['min'] and not (0.4 <= rec['km'] / (rec['min'] / 60) <= 7): fl.append('소요시간 확인 필요')
        rec['flags'] = fl
        if rec['n']: out.append(rec)
        state[cid] = {'mod': mod, **{k: rec[k] for k in ('start', 'end', 'line', 'gkm') if k in rec}}
    log(f'GPX 새로 받음 {gpx_done}건 · 선 없음 {nogpx}건')
    return out, calls


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', default='feed'); ap.add_argument('--mock', action='store_true'); ap.add_argument('--probe', action='store_true')
    a = ap.parse_args(argv)
    cfg = load_cfg(); fetch = http_get; key = os.environ.get('DURUNUBI_KEY', '')
    if a.mock:
        from . import durunubi_mock as m
        fetch = m.fetch; key = 'MOCK'; cfg = {**cfg, 'gpxSleep': 0}
    if not key:
        print('DURUNUBI_KEY 가 없습니다. 공공데이터포털에서 받은 두루누비 인증키를 저장소 Secrets 에 DURUNUBI_KEY 로 넣어 주세요.'); return 1
    if a.probe:
        try:
            its, tot = parse_items(fetch(api_url(key, cfg['courseOp'], {'numOfRows': 2, 'pageNo': 1, 'brdDiv': cfg['brdDiv'][0]})))
        except DurunubiError as e:
            print('오류:', e); return 1
        print('전체 코스 수:', tot)
        for i in its[:2]:
            print(json.dumps({k: (str(v)[:60]) for k, v in i.items()}, ensure_ascii=False))
        miss = [k for k, names in T.items() if its and not any(n in its[0] for n in names)]
        print('찾지 못한 항목:', miss or '없음'); return 0
    os.makedirs(a.out, exist_ok=True)
    sp = os.path.join(a.out, 'trails_state.json')
    try: state = json.load(open(sp, encoding='utf-8'))
    except Exception: state = {}
    try:
        out, calls = collect(key, cfg, fetch, state=state)
    except DurunubiError as e:
        print('수집 실패:', e); return 1
    if not out:
        print('받은 코스가 없어 저장하지 않습니다'); return 1
    now = datetime.datetime.now(KST).isoformat(timespec='seconds')
    doc = {'schema': 'GUNGRI_TRAILS_V1', 'generatedAt': now, 'source': '한국관광공사 두루누비 정보 서비스(공공데이터포털 15101974)', 'trails': out}
    json.dump(doc, open(os.path.join(a.out, 'gungri_trails.json'), 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    json.dump(state, open(sp, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    print(f'길 저장: {len(out)}개 · 선 있음 {sum(1 for t in out if t.get("line"))}개 · 확인 필요 {sum(1 for t in out if t["flags"])}개 · 호출 {calls}건')
    return 0


if __name__ == '__main__':
    sys.exit(main())
