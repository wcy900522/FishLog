"""Server-only Tianditu geoservices; normalized results never imply fishing access."""
import asyncio
import json
import time
from collections import OrderedDict
from copy import deepcopy
import httpx
from app.core.config import settings
from app.services.coordinates import validate

_CACHE=OrderedDict()
_LOCK=asyncio.Lock()
_LAST=0.0
MESSAGES={'not_configured':'天地图地点服务未配置','timeout':'地点服务超时，请重试','upstream_unavailable':'地点服务暂不可用','provider_rejected':'地点服务授权、配额或参数异常，请联系管理员','invalid_response':'地点服务返回格式异常'}

def failure(code):
    return {'status':'unavailable','error_code':code,'message':MESSAGES[code],'results':[],'source':'tianditu','search_enabled':False}

def point(value):
    try:
        if isinstance(value,str):lon,lat=value.split(',')[:2]
        else:lon,lat=value['lon'],value['lat']
        return validate(lat,lon)
    except (KeyError,ValueError,TypeError,OverflowError):return None

def item(raw,kind='place'):
    xy=point(raw.get('lonlat') or raw.get('location') or raw)
    if not xy:return None
    name=str(raw.get('name') or raw.get('keyWord') or '')[:150]
    # Classification labels describe places, never permission to fish.
    if kind!='administrative':
        kind=next((label for word,label in [('码头','pier'),('海洋牧场','marine_ranch'),('海岸','coast')] if word in name),'place')
        if kind=='place' and name.endswith('岛') and not any(name.endswith(city_name) for city_name in ('青岛','秦皇岛','葫芦岛')):
            kind='island'
    return {'name':name,'latitude':xy[0],'longitude':xy[1],'address':str(raw.get('address') or '')[:300],
            'province':raw.get('province'),'city':raw.get('city'),'district':raw.get('county'),
            'admin_code':str(raw.get('adminCode') or ''),'place_type':kind,'source':'tianditu',
            'source_crs':'CGCS2000','coordinate_crs':'WGS84','coordinate_source':'tianditu_search',
            'coordinate_operation':'CGCS2000 geographic aligned to WGS84 at app precision; no GCJ offset',
            'type_basis':'provider_area' if kind=='administrative' else 'name_hint','fishing_permission':'unknown','needs_click':kind=='administrative'}

class TiandituProvider:
    @staticmethod
    async def request(path,params):
        global _LAST
        if not settings.TIANDITU_SERVER_KEY:return failure('not_configured')
        cache_key=(path,json.dumps(params,sort_keys=True,ensure_ascii=False))
        # Single deployed worker: serialize all provider calls and bound queue wait.
        try:await asyncio.wait_for(_LOCK.acquire(),timeout=6)
        except asyncio.TimeoutError:return failure('timeout')
        try:
            now=time.monotonic();cached=_CACHE.get(cache_key)
            if cached and now-cached[0]<300:return deepcopy(cached[1])
            await asyncio.sleep(max(0,1-(time.monotonic()-_LAST)))
            _LAST=time.monotonic()
            try:
                async with httpx.AsyncClient(timeout=httpx.Timeout(10,connect=5),trust_env=False) as client:
                    res=await client.get(settings.TIANDITU_GEO_URL+path,params={**params,'tk':settings.TIANDITU_SERVER_KEY},headers={'User-Agent':'AnglrLog/3.2 (+https://www.anglrlog.com/)'})
                    res.raise_for_status();data=res.json()
                if not isinstance(data,dict):return failure('invalid_response')
                status=data.get('status');code=status.get('infocode') if isinstance(status,dict) else status
                if str(code) not in ['0','1000'] and not (code is None and data.get('data')):return failure('provider_rejected')
                # Never return/log full provider exceptions or credentials.
                _CACHE[cache_key]=(time.monotonic(),data);_CACHE.move_to_end(cache_key)
                while len(_CACHE)>128:_CACHE.popitem(last=False)
                return deepcopy(data)
            except httpx.TimeoutException:return failure('timeout')
            except (httpx.HTTPError,ValueError,TypeError):return failure('upstream_unavailable')
        finally:_LOCK.release()

    @staticmethod
    async def search(keyword,city=None,limit=8):
        query={'keyWord':' '.join(filter(None,[city,keyword])).strip(),'queryType':1,'level':12,'mapBound':'73,3,135,54','start':0,'count':min(10,max(1,limit))}
        data=await TiandituProvider.request('/v2/search',{'postStr':json.dumps(query,ensure_ascii=False),'type':'query'})
        if data.get('error_code'):return data
        results=[]
        for raw in data.get('pois') or []:
            parsed=item(raw)
            if parsed:results.append(parsed)
        if data.get('area'):
            parsed=item(data['area'],'administrative')
            if parsed:results.append(parsed)
        return {'status':'ok' if results else 'empty','results':results[:limit],'source':'tianditu','search_enabled':True,'message':'地图地名仅供选址，不代表允许垂钓'}

    @staticmethod
    async def geocode(address):
        data=await TiandituProvider.request('/geocoder',{'ds':json.dumps({'keyWord':address},ensure_ascii=False)})
        if data.get('error_code'):return data
        raw=data.get('location') or {};parsed=item(raw)
        if parsed:
            try:score=float(raw.get('score') or 0)
            except (TypeError,ValueError):score=0
            parsed.update(match_score=score,match_level=str(raw.get('level') or ''))
        return {'status':'ok' if parsed else 'empty','results':[parsed] if parsed else [],'source':'tianditu'}

    @staticmethod
    async def reverse(latitude,longitude):
        lat,lon=validate(latitude,longitude)
        data=await TiandituProvider.request('/geocoder',{'postStr':json.dumps({'lon':lon,'lat':lat,'ver':1}),'type':'geocode'})
        if data.get('error_code'):return data
        raw=data.get('result') or {};address=raw.get('addressComponent') or {}
        return {'status':'ok' if raw else 'empty','source':'tianditu','latitude':lat,'longitude':lon,'coordinate_crs':'WGS84',
                'address':raw.get('formatted_address'),'province':address.get('province'),'city':address.get('city') or address.get('province'),
                'district':address.get('county'),'admin_code':address.get('county_code')}

    @staticmethod
    async def administrative(keyword):
        data=await TiandituProvider.request('/v2/administrative',{'postStr':json.dumps({'searchWord':keyword,'searchType':1,'needSubInfo':False,'needAll':False,'needPolygon':False,'needPre':False},ensure_ascii=False)})
        if data.get('error_code'):
            fallback=await TiandituProvider.search(keyword)
            areas=[x for x in fallback.get('results',[]) if x.get('place_type')=='administrative']
            if areas:return {'status':'ok','source':'tianditu','method':'v2_search_area','results':areas,'boundary_available':False,'message':'返回地名搜索的行政区域参考点；不包含行政边界'}
            return data
        rows=data.get('data') or []
        if isinstance(rows,dict):rows=rows.get('district') or []
        result=[]
        for raw in rows:
            parsed=item({**raw,'lonlat':raw.get('center') or raw.get('lonlat')},'administrative')
            if parsed:result.append(parsed)
        return {'status':'ok' if result else 'empty','results':result,'source':'tianditu'}
