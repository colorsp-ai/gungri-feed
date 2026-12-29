"""문화포털 공연·전시(한국문화정보원 '한눈에보는문화정보조회서비스') → 궁리 행사(events) 보충 수집.
TourAPI에는 구리·남양주 같은 지역 행사가 거의 없어, 공연·전시·문화행사를 여기서 더 받습니다.

사전 준비(한 번): 공공데이터포털 15138937 '한국문화정보원_한눈에보는문화정보조회서비스' 활용신청 → 승인
사용:  CULTURE_KEY=발급키 python -m collector.culture --probe      (응답 첫 항목의 항목 이름만 보기 — 처음 1회)
       CULTURE_KEY=발급키 python -m collector.culture --out feed   (feed/gungri_feed.json 의 events 에 합침)
       python -m collector.culture --mock --out /tmp/x            (키 없이 동작 확인)
키: CULTURE_KEY(없으면 TOURAPI_KEY 를 대신 시도 — 공공데이터포털 키는 계정당 하나라 같은 값인 경우가 많음).
호출 주소는 환경변수 CULTURE_URL 또는 config.json 의 culture.url 로 바꿀 수 있습니다.
원칙: 출처(문화포털)를 적고, 사진은 받지 않으며(저작권 확인 불가), 공개는 앱에서 검수 후에만 합니다 — TourAPI 행사와 같음."""
import argparse, datetime, json, os, re, sys, time, urllib.parse, urllib.request
from . import mapping, taxonomy, senuri

HERE = os.path.dirname(os.path.abspath(__file__))
KST = datetime.timezone(datetime.timedelta(hours=9))
DEF = {
    'url': 'https://apis.data.go.kr/B553457/cultureinfo/period2',
    'rows': 100, 'maxPages': 40, 'daysAhead': 60, 'maxSpanDays': 120,
    'keepRegions': ['경기', '서울', '인천'],
    # 서울은 구리·남양주에서 가까운 구만 받음(전부 받으면 유료 공연이 피드를 덮음). 비우면 서울 전체
    'seoulNear': ['광진구', '성동구', '중랑구', '동대문구', '노원구', '도봉구', '강북구', '성북구', '강동구', '송파구', '종로구', '중구'],
    'excludeRealm': [], 'pageParam': 'PageNo', 'rowsParam': 'numOfrows',
}
SOURCE_LABEL = '문화포털 공연·전시 (한국문화정보원)'
SOURCE_PAGE = 'https://www.culture.go.kr/'
T = {
    'seq': ['seq', 'id', 'contentid'], 'title': ['title', 'prfnm', 'name'],
    'start': ['startDate', 'prfpdfrom', 'start'], 'end': ['endDate', 'prfpdto', 'end'],
    'place': ['place', 'fcltynm', 'placeNm', 'venue'], 'realm': ['realmName', 'realm', 'genrenm'],
    'area': ['area', 'sido', 'sidoNm'], 'sigungu': ['sigungu', 'gugun', 'gungu', 'sigunguNm'],
    'price': ['price', 'ticketPrice'], 'phone': ['phone', 'tel'], 'url': ['url', 'placeUrl', 'link'],
    'addr': ['placeAddr', 'addr', 'address'], 'lat': ['gpsY', 'lat', 'mapy'], 'lng': ['gpsX', 'lng', 'mapx'],
    'desc': ['contents1', 'contents', 'description', 'subTitle'],
}


def cfg():
    try:
        c = json.load(open(os.path.join(HERE, 'config.json'), encoding='utf-8')).get('culture', {})
    except Exception:
        c = {}
    d = {**DEF, **c}
    if os.environ.get('CULTURE_URL'):
        d['url'] = os.environ['CULTURE_URL']
    return d


def pick(d, key):
    low = {k.lower(): v for k, v in d.items()}
    for n in T[key]:
        v = low.get(n.lower())
        if v:
            return v.strip()
    return ''


def _key():
    k = os.environ.get('CULTURE_KEY') or os.environ.get('TOURAPI_KEY') or ''
    return urllib.parse.quote(urllib.parse.unquote(k), safe='') if k else ''


def fetch(c, key, page, frm, to, opener=None):
    q = f"serviceKey={key}&{c['pageParam']}={page}&{c['rowsParam']}={c['rows']}&from={frm}&to={to}"
    url = c['url'] + ('&' if '?' in c['url'] else '?') + q
    req = urllib.request.Request(url, headers={'User-Agent': 'gungri-collector'})
    last = None
    for i in range(3):
        try:
            with (opener or urllib.request.urlopen)(req, timeout=40) as r:
                return r.read().decode('utf-8', 'replace')
        except Exception as e:  # 일시 오류는 다시 시도
            last = e; time.sleep(2 * (i + 1))
    raise RuntimeError(f'호출 실패: {last}')


def region_of(area, addr=''):
    base = (area or addr or '').strip()
    for k, v in mapping.ADDR_REGION:
        if base.startswith(k):
            return v
    return ''


def keep(it, c, today):
    """받을 항목인가(권역·기간·분야)"""
    reg = region_of(pick(it, 'area'), pick(it, 'addr'))
    if reg not in c['keepRegions']:
        return None
    if reg == '서울' and c['seoulNear'] and pick(it, 'sigungu') not in c['seoulNear']:
        return None
    st, en = mapping.ymd(pick(it, 'start')), mapping.ymd(pick(it, 'end'))
    if not st or not en or en < today.isoformat():
        return None
    try:
        span = (datetime.date.fromisoformat(en) - datetime.date.fromisoformat(st)).days
    except ValueError:
        return None
    if span > c['maxSpanDays'] or pick(it, 'realm') in c['excludeRealm']:
        return None
    return reg


def record(it, reg, checked):
    seq = pick(it, 'seq'); title = mapping.clean(pick(it, 'title'))
    desc = mapping.clean(pick(it, 'desc')); realm = mapping.clean(pick(it, 'realm'))
    addr = mapping.clean(pick(it, 'addr')) or ' '.join(x for x in [pick(it, 'area'), pick(it, 'sigungu')] if x)
    th = [x for x in [realm] if x]
    rec = {
        'feedId': 'CP-E-' + seq, 'contentId': seq, 'contentTypeId': '15', 'source': 'CULTURE',
        'name': title, 'start_date': mapping.ymd(pick(it, 'start')), 'end_date': mapping.ymd(pick(it, 'end')),
        'place_name': mapping.clean(pick(it, 'place')), 'address': addr, 'region': reg,
        'city': pick(it, 'sigungu') or mapping.city_of(addr), 'fee': mapping.clean(pick(it, 'price')),
        'phone': mapping.clean(pick(it, 'phone')), 'why': (mapping.first_sentence(desc) if desc else (realm + ' · 문화포털' if realm else '')),
        'summary': desc[:400], 'theme': th, 'sub': taxonomy.sub_of_event(title, th),
        'source_url': mapping.href(pick(it, 'url')) or SOURCE_PAGE, 'source_label': SOURCE_LABEL,
        'lat': mapping._num(pick(it, 'lat')), 'lng': mapping._num(pick(it, 'lng')), 'checkedAt': checked,
    }
    return {k: v for k, v in rec.items() if v not in ('', None, [])}


def collect(c, key, today, fetcher=fetch):
    frm = today.strftime('%Y%m%d'); to = (today + datetime.timedelta(days=c['daysAhead'])).strftime('%Y%m%d')
    out, seen, total_seen = [], set(), 0
    for page in range(1, c['maxPages'] + 1):
        items, total = senuri.items(fetcher(c, key, page, frm, to))
        total_seen += len(items)
        for it in items:
            seq = pick(it, 'seq')
            if not seq or seq in seen:
                continue
            seen.add(seq)
            reg = keep(it, c, today)
            if reg and mapping.clean(pick(it, 'title')):
                out.append(record(it, reg, today.isoformat()))
        if not items or len(items) < c['rows'] or (total is not None and page * c['rows'] >= total):
            break
    return out, total_seen


def merge(feed_events, new, today):
    """CP-E- 는 매번 새 목록으로 갈아 끼움(취소·삭제 반영) · 그 밖(TA-E- 등)은 그대로 · 끝난 행사 제외"""
    rest = [x for x in feed_events if not str(x.get('feedId', '')).startswith('CP-E-')]
    return sorted(rest + new, key=lambda x: x.get('start_date') or '')


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', default='feed'); ap.add_argument('--probe', action='store_true'); ap.add_argument('--mock', action='store_true')
    a = ap.parse_args(argv)
    c = cfg(); today = datetime.datetime.now(KST).date(); key = _key()
    if a.mock:
        mock = open(os.path.join(HERE, 'mock_culture.xml'), encoding='utf-8').read()
        fetcher = lambda *x, **k: mock; key = 'MOCK'
    else:
        fetcher = fetch
    if not key:
        print('CULTURE_KEY(또는 TOURAPI_KEY)가 없어 문화포털 수집을 건너뜁니다', file=sys.stderr); return 0
    if a.probe:
        txt = fetcher(c, key, 1, today.strftime('%Y%m%d'), (today + datetime.timedelta(days=7)).strftime('%Y%m%d'))
        print(txt[:600].replace('\n', ' '))
        items, total = senuri.items(txt)
        print('전체', total, '· 이번 쪽', len(items), '· 항목:', sorted(items[0].keys()) if items else '-')
        return 0
    path = os.path.join(a.out, 'gungri_feed.json')
    try:
        feed = json.load(open(path, encoding='utf-8'))
    except (FileNotFoundError, json.JSONDecodeError):
        print('피드가 없어 건너뜁니다', file=sys.stderr); return 0
    try:
        new, seen = collect(c, key, today, fetcher)
    except Exception as e:
        print('문화포털 수집 실패(기존 피드는 그대로 둠):', e, file=sys.stderr); return 0
    if seen and not new:
        print(f'문화포털 {seen}건 중 받을 항목 0건 — 지역·분야 설정 또는 응답 항목 이름을 확인하세요(--probe)')
    feed['events'] = merge(feed.get('events', []), new, today)
    st = feed.setdefault('stats', {}); st['events'] = len(feed['events']); st['cultureEvents'] = len(new)
    feed.setdefault('log', []).append(f'문화포털 행사 {len(new)}건 반영(받은 {seen}건 중)')
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(feed, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)
    print(f'문화포털 행사 {len(new)}건 반영 · 전체 행사 {len(feed["events"])}건')
    return 0


if __name__ == '__main__':
    sys.exit(main())
