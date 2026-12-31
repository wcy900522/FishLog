"""Resolve user-supplied place information without guessing unknown legacy datums."""
import asyncio
from copy import deepcopy
from datetime import datetime, timezone
import re
from fastapi import HTTPException
from app.services.coordinates import validate, verified
from app.services.tianditu import TiandituProvider


def compact(value):
    return re.sub(r'[\s,，·（）()]', '', str(value or '')).casefold()


def local_name(value, province='', city=''):
    value = compact(value)
    for area in [province, city]:
        area = compact(area)
        variants = [area, re.sub(r'(省|市)$', '', area)]
        for prefix in variants:
            if prefix and value.startswith(prefix):
                value = value[len(prefix):]
                break
    return value


def in_region(item, province, city):
    address = compact(' '.join(str(item.get(k) or '') for k in ['address','province','city','district']))
    return all(re.sub(r'(省|市)$', '', compact(area)) in address for area in [province,city] if area)


def resolved(item, text, accuracy):
    item = {**item, 'location_accuracy':accuracy}
    return {'status':'resolved','selected':item,'results':[item], 'location_text':text,
            'message':'已定位到'+str(item.get('name') or text)+('（地点范围）' if accuracy=='area_reference' else '')}


def _enrich_region(row):
    address = compact(row.get('address'))
    # POI responses frequently put the full administrative area only in the address.
    region = re.match(r'^(北京市|天津市|重庆市|上海市|.{2,9}?(?:省|自治区))(.{2,9}?(?:市|自治州|地区|盟))?', address)
    if region:
        prov, locality = region.groups()
        row = {**row, 'province':row.get('province') or prov,
               'city':row.get('city') or (prov if prov.endswith('市') else locality)}
    return row


def ranked_places(candidates, keyword, province, city, detailed_address=False):
    ranked = []
    suffix_re = re.compile(
        r'(?:国家|省级|市级)?(?:风景名胜区|风景区|旅游度假区|度假区|景区|湿地公园|森林公园|海滨浴场|浴场|公园|'
        r'水库|垂钓园|垂钓中心|钓场|渔港|港口|港|码头|防波堤|海滨|海滩|海域|海湾|湾)'
    )
    for row in candidates:
        if row.get('needs_click') or row.get('place_type') == 'administrative':
            continue
        row = _enrich_region(row)
        address = compact(row.get('address'))
        place_province = province or row.get('province')
        place_city = city or row.get('city')
        title = local_name(row.get('name'), place_province, place_city)
        term = local_name(keyword, place_province, place_city)
        if len(term) < 2:
            continue
        if title == term:
            rank = 0
        elif detailed_address and local_name(address, place_province, place_city) == term:
            rank = 0
        elif title.startswith(term) and suffix_re.fullmatch(title[len(term):]):
            rank = 2
        elif term.endswith(title) and len(title) >= 2 and (place_city or place_province):
            # e.g. user searches "青岛栈桥" and Tianditu returns POI "栈桥" inside Qingdao
            prefix = term[:-len(title)]
            if prefix and (prefix in compact(place_city) or prefix in compact(place_province)):
                rank = 1
            else:
                continue
        else:
            continue
        local_address = local_name(address, place_province, place_city)
        area_name = re.sub(r'(?:水库|钓场|垂钓园|渔港|码头)$', '', term)
        same_district = len(area_name) >= 2 and re.search(re.escape(area_name) + r'(?:市|县|区|镇)', local_address)
        ranked.append(((rank, not same_district), row))
    return sorted(ranked, key=lambda entry:entry[0])


def _candidate_list(rows, province='', city='', limit=8):
    seen = set()
    preferred = []
    others = []
    for raw in rows or []:
        row = _enrich_region(raw)
        lat, lon = row.get('latitude'), row.get('longitude')
        if lat is None or lon is None:
            continue
        key = (compact(row.get('name')), round(float(lat), 5), round(float(lon), 5))
        if key in seen:
            continue
        seen.add(key)
        entry = {**row, 'location_accuracy': 'area_reference'}
        if (province or city) and in_region(entry, province, city):
            preferred.append(entry)
        else:
            others.append(entry)
    return (preferred + others)[:limit]


async def _resolve(name, province='', city='', location_text=None):
    text = (location_text or name or '').strip()
    if not text:
        return {'status':'not_found','results':[],'message':'请提供钓点名称或详细地址。'}
    pasted=re.fullmatch(r'WGS84\s*:\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)',text,re.I)
    if pasted:
        try:lat,lon=validate(*pasted.groups())
        except ValueError:return {'status':'not_found','results':[],'message':'定位坐标超出有效范围。'}
        return resolved({'name':name or text,'latitude':lat,'longitude':lon,'coordinate_crs':'WGS84','coordinate_source':'manual_wgs84'},text,'point')
    if '://' in text:
        return {'status':'not_found','results':[],'message':'请粘贴定位中的地点名称和详细地址，或在地图上点选位置。'}
    keyword=local_name(text,province,city)
    if len(keyword)<2:
        # Allow searching a city/district name directly to navigate the picker map.
        fallback_term = compact(text)
        if len(fallback_term) < 2:
            return {'status':'not_found','results':[],'message':'请补充具体地点或详细地址，不能仅填写单个字。'}
        keyword = text
    query=' '.join(dict.fromkeys(x for x in [province,city] if x))
    detailed_address = bool(re.search(r'(路|街|巷).{0,30}[\d一二三四五六七八九十]+号', keyword))
    name_term = local_name(name, province, city)
    ranked = []
    raw_candidates = []
    if location_text and name_term and name_term != keyword and not detailed_address:
        scoped_query = ' '.join(filter(None, [query, location_text]))
        scoped = await TiandituProvider.search(name_term, city=scoped_query, limit=10)
        if not scoped.get('error_code'):
            raw_candidates.extend(scoped.get('results', []))
        ranked = ranked_places(scoped.get('results', []), name_term, province, city)
        # Require evidence of the supplied address before accepting a name-only hit.
        ranked = [(rank, row) for rank, row in ranked if keyword in compact(row.get('address'))]
    if not ranked:
        response = await TiandituProvider.search(keyword, city=query, limit=10)
        if response.get('error_code'):
            return response
        raw_candidates.extend(response.get('results', []))
        ranked = ranked_places(response.get('results', []), keyword, province, city, detailed_address)
    if ranked:
        candidates = _candidate_list([row for _, row in ranked] + raw_candidates, province, city)
        for _, row in ranked:
            if in_region(row,province,city):
                res = resolved(row,text,'area_reference')
                if len(candidates) > 1:
                    res['results'] = candidates
                return res
        if province or city:
            row = ranked[0][1]
            area = await TiandituProvider.reverse(row['latitude'],row['longitude'])
            if area.get('status') == 'ok' and in_region(area,province,city):
                row = {**row, **{k:area.get(k) for k in ('province','city','district')}}
                res = resolved(row,text,'area_reference')
                if len(candidates) > 1:
                    res['results'] = candidates
                return res

    # Try Tianditu geocoder for exact landmark/address hits (e.g. "青岛栈桥", street addresses)
    geo_query = ' '.join(filter(None, [query, text]))
    geo_response = await TiandituProvider.geocode(geo_query)
    if not geo_response.get('error_code'):
        geo_rows = geo_response.get('results', [])
        if geo_rows:
            row = geo_rows[0]
            score = row.get('match_score', 0)
            level = row.get('match_level', '')
            if (detailed_address and score >= 95 and level in ['地名地址', '门址', '兴趣点']) or (
                not detailed_address and score >= 98 and level in ['兴趣点', '门址']
            ):
                area = await TiandituProvider.reverse(row['latitude'], row['longitude'])
                if area.get('status') == 'ok' and in_region(area, province, city):
                    enriched = {**row, **{k: area.get(k) for k in ('province', 'city', 'district')}}
                    accuracy = 'point' if detailed_address else 'area_reference'
                    res = resolved(enriched, text, accuracy)
                    candidates = _candidate_list([enriched] + raw_candidates, province, city)
                    if len(candidates) > 1:
                        res['results'] = candidates
                    return res
            raw_candidates.insert(0, row)

    # Return selectable candidates so the user can choose a location or pan the map.
    candidates = _candidate_list(raw_candidates, province, city)
    if candidates:
        return {
            'status': 'candidates',
            'results': candidates,
            'location_text': text,
            'message': f'找到 {len(candidates)} 个候选位置，请点选或直接在地图上点击定位。',
        }

    return {'status':'not_found','results':[],
            'message':'未找到该地点，可补充城市、地址或在地图上点选。'}


async def resolve_location(name, province='', city='', location_text=None):
    try:return await asyncio.wait_for(_resolve(name,province or '',city or '',location_text),20)
    except asyncio.TimeoutError:return {'status':'unavailable','error_code':'timeout','results':[],'message':'定位服务超时，请重试；填写的信息已保留。'}


async def prepare_location(data, previous=None):
    has_lat=data.latitude is not None;has_lon=data.longitude is not None
    if has_lat!=has_lon:raise HTTPException(422,'经纬度需要同时提供，或仅提供定位信息让系统自动获取。')
    if has_lat:
        same=previous is not None and previous.latitude is not None and previous.longitude is not None and all(
            round(float(getattr(previous,k)),6)==round(getattr(data,k),6) for k in ['latitude','longitude'])
        if same and data.coordinate_crs=='UNKNOWN':
            data.coordinate_crs=previous.coordinate_crs;data.coordinate_source=previous.coordinate_source
            return data
        if data.coordinate_crs!='WGS84' or data.coordinate_source=='legacy_unverified':raise HTTPException(422,'请提供明确的定位信息或有效 WGS84 坐标。')
        return data
    if previous is not None and verified(previous) and data.location_text is None and all(getattr(previous,k)==getattr(data,k) for k in ['name','province','city']):
        for k in ['latitude','longitude','coordinate_crs','coordinate_source']:setattr(data,k,getattr(previous,k))
        return data
    result=await resolve_location(data.name,data.province,data.city,data.location_text)
    if result.get('status')!='resolved':raise HTTPException(503 if result.get('error_code') else 422,result.get('message','无法确定钓点位置，请补充详细定位信息。'))
    selected=result['selected']
    for k in ['latitude','longitude','coordinate_crs','coordinate_source','location_accuracy']:setattr(data,k,selected[k])
    data.province = data.province or selected.get('province')
    data.city = data.city or selected.get('city')
    data.location_text=result['location_text']
    return data


def location_metadata(data, previous=None):
    meta=deepcopy(getattr(previous,'catalog_data',None) or {})
    if data.location_text is not None:meta['location_input']=data.location_text
    if data.location_accuracy is not None:
        meta['coordinate_accuracy']=data.location_accuracy
        meta['coordinate_evidence']='用户定位资料经天地图解析 / 选点；范围坐标不等于具体钓位' if data.coordinate_source=='tianditu_search' else '用户提供的定位坐标'
        meta['coordinate_resolved_at']=datetime.now(timezone.utc).isoformat()
    return meta or None


def persistence_values(data, previous=None):
    values=data.model_dump(exclude={'location_text','location_accuracy'})
    values['catalog_data']=location_metadata(data,previous)
    return values
