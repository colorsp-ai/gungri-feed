"""전국문화축제표준데이터(공공데이터포털 15013104) → 궁리 행사(events) 보충 수집.
전국 시·군이 직접 등록하는 축제라서 TourAPI에 없는 구리·남양주 지역 축제가 들어 있을 수 있습니다.

사전 준비(한 번): 공공데이터포털 '전국문화축제표준데이터' 오픈API 활용신청 → 승인 → 인증키를 FESTIVAL_KEY (없으면 CULTURE_KEY, TOURAPI_KEY 순으로 대신 시도)
사용:  FESTIVAL_KEY=발급키 python -m collector.festival_std --probe     (응답 첫 항목의 항목 이름 보기 — 처음 1회)
       FESTIVAL_KEY=발급키 python -m collector.festival_std --out feed  (feed/gungri_feed.json 의 events 에 합침)
       python -m collector.festival_std --mock --out /tmp/x             (키 없이 동작 확인)
주소는 환경변수 FESTIVAL_URL 또는 config.json 의 festival.url 로 바꿀 수 있습니다(포털 '요청주소' 그대로).
원칙: 출처(전국문화축제표준데이터)를 적고, 사진은 받지 않으며, 공개는 앱에서 검수 후에만 합니다."""
import argparse, datetime, hashlib, json, os, sys, time, urllib.parse, urllib.request
from . import mapping, taxonomy, senuri, culture

HERE = os.path.dirname(os.path.abspath(__file__))
KST = datetime.timezone(datetime.timedelta(hours=9))
PREFIX = 'FS-E-'
DEF = {
    'url': 'https://api.data.go.kr/openapi/tn_pubr_public_cltur_fstvl_api',
    'rows': 100, 'maxPages': 40, 'daysAhead': 60, 'maxSpanDays': 120,
    'keepRegions': ['경기', '서울', '인천'],
    'seoulNear': culture.DEF['seoulNear'],
}
SOURCE_LABEL = '전국문화축제표준데이터 (공공데이터포털)'
SOURCE_PAGE = 'https://www.data.go.kr/data/15013104/standard.do'
T = {
    'name': ['fstvlNm', 'festivalNm', '축제명'], 'place': ['opar', '개최장소'],
    'start': ['fstvlStartDate', '축제시작일자'], 'end': ['fstvlEndDate', '축제종료일자'],
    'desc': ['fstvlCo', '축제내용'], 'org': ['mnnstNm', 'auspcInsttNm', '주관기관명', '주최기관명'],
    'phone': ['phoneNumber', '전화번호'], 'url': ['homepageUrl', '홈페이지주소'], 'info': ['relateInfo', '관련정보'],
    'road': ['rdnmadr', '소재지도로명주소'], 'lot': ['lnmadr', '소재지지번주소'],
    'lat': ['latitude', '위도'], 'lng': ['longitude', '경도'],
}


def cfg():
    try:
        c = json.load(open(os.path.join(HERE, 'config.json'), encoding='utf-8')).get('festival', {})
    except Exception:
        c = {}
    d = {**DEF, **c}
    if os.environ.get('FESTIVAL_URL'):
        d['url'] = os.environ['FESTIVAL_URL']
    return d


def pick(d, key):
    low = {k.lower(): v for k, v in d.items()}
    for n in T[key]:
        v = low.get(n.lower())
        if v:
            return v.strip()
    return ''


def _key():
    k = os.environ.get('FESTIVAL_KEY') or os.environ.get('CULTURE_KEY') or os.environ.get('TOURAPI_KEY') or ''
    return urllib.parse.quote(urllib.parse.unquote(k), safe='') if k else ''


def fetch(c, key, page, opener=None):
    url = c['url'] + ('&' if '?' in c['url'] else '?') + f"serviceKey={key}&pageNo={page}&numOfRows={c['rows']}&type=xml"
    req = urllib.request.Request(url, headers={'User-Agent': 'gungri-collector'})
    last = None
    for i in range(3):
        try:
            with (opener or urllib.request.urlopen)(req, timeout=40) as r:
                return r.read().decode('utf-8', 'replace')
        except Exception as e:
            last = e; time.sleep(2 * (i + 1))
    raise RuntimeError(f'호출 실패: {last}')


def keep(it, c, today):
    addr = pick(it, 'road') or pick(it, 'lot')
    reg = culture.region_of(addr)
    if reg not in c['keepRegions']:
        return None
    parts = addr.split()
    if reg == '서울' and c['seoulNear'] and (len(parts) < 2 or parts[1] not in c['seoulNear']):
        return None
    st, en = mapping.ymd(pick(it, 'start')), mapping.ymd(pick(it, 'end')) or mapping.ymd(pick(it, 'start'))
    horizon = (today + datetime.timedelta(days=c['daysAhead'])).isoformat()
    if not st or en < today.isoformat() or st > horizon:
        return None
    try:
        if (datetime.date.fromisoformat(en) - datetime.date.fromisoformat(st)).days > c['maxSpanDays']:
            return None
    except ValueError:
        return None
    return reg


def record(it, reg, checked):
    name = mapping.clean(pick(it, 'name')); st = mapping.ymd(pick(it, 'start'))
    en = mapping.ymd(pick(it, 'end')) or st
    addr = mapping.clean(pick(it, 'road') or pick(it, 'lot')); desc = mapping.clean(pick(it, 'desc'))
    fid = PREFIX + hashlib.md5((name + st + addr).encode('utf-8')).hexdigest()[:10]
    rec = {
        'feedId': fid, 'contentId': fid[len(PREFIX):], 'contentTypeId': '15', 'source': 'FESTIVAL_STD',
        'name': name, 'start_date': st, 'end_date': en, 'place_name': mapping.clean(pick(it, 'place')), 'address': addr,
        'region': reg, 'city': mapping.city_of(addr), 'organizer': mapping.clean(pick(it, 'org')),
        'phone': mapping.clean(pick(it, 'phone')), 'why': mapping.first_sentence(desc) if desc else '지역 문화축제',
        'summary': desc[:400], 'theme': ['축제'], 'sub': taxonomy.sub_of_event(name, ['축제']),
        'source_url': mapping.href(pick(it, 'url')) or mapping.href(pick(it, 'info')) or SOURCE_PAGE, 'source_label': SOURCE_LABEL,
        'lat': mapping._num(pick(it, 'lat')), 'lng': mapping._num(pick(it, 'lng')), 'checkedAt': checked,
    }
    return {k: v for k, v in rec.items() if v not in ('', None, [])}


def collect(c, key, today, fetcher=fetch):
    out, seen, n = [], set(), 0
    for page in range(1, c['maxPages'] + 1):
        items, total = senuri.items(fetcher(c, key, page))
        n += len(items)
        for it in items:
            reg = keep(it, c, today)
            if reg and mapping.clean(pick(it, 'name')):
                r = record(it, reg, today.isoformat())
                if r['feedId'] not in seen:
                    seen.add(r['feedId']); out.append(r)
        if not items or len(items) < c['rows'] or (total is not None and page * c['rows'] >= total):
            break
    return out, n


def merge(feed_events, new):
    rest = [x for x in feed_events if not str(x.get('feedId', '')).startswith(PREFIX)]
    # 같은 축제가 TourAPI(TA-E)에도 있으면 TourAPI 쪽을 남김(이름·시작일 같음)
    have = {(mapping.clean(x.get('name', '')).replace(' ', ''), x.get('start_date')) for x in rest}
    new = [x for x in new if (x['name'].replace(' ', ''), x.get('start_date')) not in have]
    return sorted(rest + new, key=lambda x: x.get('start_date') or '')


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', default='feed'); ap.add_argument('--probe', action='store_true'); ap.add_argument('--mock', action='store_true')
    a = ap.parse_args(argv)
    c = cfg(); today = datetime.datetime.now(KST).date(); key = _key()
    if a.mock:
        mock = open(os.path.join(HERE, 'mock_festival.xml'), encoding='utf-8').read()
        fetcher = lambda *x, **k: mock; key = 'MOCK'
    else:
        fetcher = fetch
    if not key:
        print('FESTIVAL_KEY(또는 CULTURE_KEY·TOURAPI_KEY)가 없어 축제 표준데이터 수집을 건너뜁니다', file=sys.stderr); return 0
    if a.probe:
        txt = fetcher(c, key, 1)
        print(txt[:500].replace('\n', ' '))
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
        print('축제 표준데이터 수집 실패(기존 피드는 그대로 둠):', e, file=sys.stderr); return 0
    if seen and not new:
        print(f'축제 표준데이터 {seen}건 중 받을 항목 0건 — 기간·지역 설정 또는 응답 항목 이름을 확인하세요(--probe)')
    feed['events'] = merge(feed.get('events', []), new)
    st = feed.setdefault('stats', {}); st['events'] = len(feed['events']); st['festivalStdEvents'] = len(new)
    feed.setdefault('log', []).append(f'축제 표준데이터 {len(new)}건 반영(받은 {seen}건 중)')
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(feed, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)
    print(f'축제 표준데이터 {len(new)}건 반영 · 전체 행사 {len(feed["events"])}건')
    return 0


if __name__ == '__main__':
    sys.exit(main())
