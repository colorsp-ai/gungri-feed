"""키 없이 시험하는 가짜 두루누비 응답(JSON + GPX)."""
import json
def _gpx(n, lat0=37.6, lon0=127.1):
    pts = ''.join(f'<trkpt lat="{lat0 + i * 0.00007:.6f}" lon="{lon0 + i * 0.00005:.6f}"><ele>10</ele></trkpt>' for i in range(n))
    return f'<?xml version="1.0"?><gpx><trk><trkseg>{pts}</trkseg></trk></gpx>'
def fetch(url):
    if url.startswith('https://mock/gpx/'):
        return _gpx(int(url.rsplit('/', 1)[1]))
    if '/routeList' in url:
        return json.dumps({'response': {'header': {'resultCode': '0000'}, 'body': {'items': {'item': [{'routeIdx': 'R1', 'routeNm': '예시 해파랑길'}]}, 'totalCount': 1}}})
    if 'serviceKey=BAD' in url:
        return '<OpenAPI_ServiceResponse><cmmMsgHeader><returnAuthMsg>SERVICE_KEY_IS_NOT_REGISTERED_ERROR</returnAuthMsg></cmmMsgHeader></OpenAPI_ServiceResponse>'
    items = [
        {'crsIdx': 'C1', 'crsKorNm': '예시 1코스', 'routeIdx': 'R1', 'crsDstnc': '3.1', 'crsTotlRqrmHour': '90', 'crsLevel': '1', 'crsSummary': '<p>바다를 따라</p> 걷는 길', 'sigun': '강릉시', 'gpxpath': 'https://mock/gpx/400', 'modifiedtime': '20261101'},
        {'crsIdx': 'C2', 'crsKorNm': '예시 2코스(거리 오류)', 'routeIdx': 'R1', 'crsDstnc': '108', 'crsTotlRqrmHour': '30', 'crsLevel': '3', 'sigun': '속초시', 'gpxpath': 'https://mock/gpx/50', 'modifiedtime': '20261101'},
        {'crsIdx': 'C3', 'crsKorNm': '선 없는 코스', 'routeIdx': 'R1', 'crsDstnc': '5', 'crsTotlRqrmHour': '2시간', 'modifiedtime': '20261101'}]
    return json.dumps({'response': {'header': {'resultCode': '0000'}, 'body': {'items': {'item': items}, 'totalCount': 3}}})
