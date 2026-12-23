"""Open-Meteo adapter: explicit units, model time, forecasts and bounded cache."""
import asyncio
from collections import OrderedDict, Counter, deque
from copy import deepcopy
from datetime import datetime, timezone
import math
import json
import logging
from pathlib import Path
import sqlite3
import time
from typing import Any
import httpx
from app.core.config import settings
from app.services.met_forecast import fetch_forecast
from app.services.weather_assistant import WMO_PRECIPITATION, summarize

CACHE: OrderedDict = OrderedDict()
# One shared request per exact coordinate; unrelated cities never wait on a hash lock.
INFLIGHT = {}
RESTORES = {}
FAILURES: OrderedDict = OrderedDict()
CACHE_DB = Path(__file__).resolve().parents[2] / '.weather-cache.sqlite'
FRESH_SECONDS = 900
MAX_CACHE_SECONDS = 3600
FORECAST_CACHE_SECONDS = 24 * 3600
RETRY_SECONDS = 30
REQUEST_BUDGET = 4
PRIMARY_HEADSTART = 1
METRICS = Counter()
LATENCIES = deque(maxlen=128)
log = logging.getLogger(__name__)
FIELDS = {'temperature':'temperature_2m','humidity':'relative_humidity_2m','apparent_temperature':'apparent_temperature',
          'wind_speed':'wind_speed_10m','wind_direction':'wind_direction_10m','gusts':'wind_gusts_10m',
          'pressure':'pressure_msl','weather_code':'weather_code'}
HOURLY = {**FIELDS, 'rain_probability':'precipitation_probability','visibility':'visibility','uv_index':'uv_index'}
ASSISTANT_CURRENT = {'uv_index': 'uv_index', 'visibility': 'visibility', 'is_day': 'is_day'}
ASSISTANT_HOURLY = {**HOURLY, 'precipitation_mm': 'precipitation',
                    'rain_mm': 'rain', 'showers_mm': 'showers', 'snow_cm': 'snowfall'}


def number(value):
    if value is None or isinstance(value,bool) or value == '': return None
    try:
        n=float(value)
        return n if math.isfinite(n) else None
    except (ValueError,TypeError): return None


def weather_label(code):
    if code is None: return None
    code=int(code)
    if code==0: return '晴'
    if code in [1,2,3]: return ['少云','多云','阴'][code-1]
    if code in [45,48]: return '雾'
    if code in [51,53,55,56,57]: return '毛毛雨'
    if code in [61,63,65,66,67,80,81,82]: return '雨'
    if code in [71,73,75,77,85,86]: return '雪'
    if code in [95,96,99]: return '雷暴'
    return '天气状态未提供'


def normalized(values, units, mapping):
    result={}
    for field,key in mapping.items():
        value=number(values.get(key));unit=units.get(key)
        if field in ['wind_speed','gusts']:
            factor={'km/h':1,'m/s':3.6,'mph':1.609344,'kn':1.852}.get(unit)
            value=value*factor if value is not None and factor else None
        if field=='temperature' or field=='apparent_temperature':
            if unit in ['°F','F'] and value is not None: value=(value-32)*5/9
        if field in ('precipitation_mm', 'rain_mm', 'showers_mm', 'snow_cm'):
            if unit != ('cm' if field == 'snow_cm' else 'mm') or value is None or value < 0:
                value = None
        if field == 'uv_index' and value is not None and value < 0:
            value = None
        result[field]=round(value,2) if value is not None else None
    result['weather']=weather_label(result.get('weather_code'))
    return result


def parse(payload, latitude, longitude, now=None):
    now=now or time.time()
    if not isinstance(payload,dict) or payload.get('error'): raise ValueError('Invalid provider payload')
    current=payload.get('current') or {}; stamp=number(current.get('time'))
    result=normalized(current,payload.get('current_units') or {},{**FIELDS, **ASSISTANT_CURRENT})
    # Do not label an old provider observation as current.
    if not stamp or abs(now-stamp)>7200:
        result={key:None for key in result}
    result.update(source='open-meteo',data_kind='model_current',observed_at=stamp,pressure_type='msl',
                  timezone=payload.get('timezone') or 'UTC',retrieved_at=datetime.fromtimestamp(now,timezone.utc).isoformat(),
                  latitude=latitude,longitude=longitude,city=None)
    hours=payload.get('hourly') or {}; times=hours.get('time') or []; rows=[]
    for i,t in enumerate(times):
        t=number(t)
        if t is None or not now-26*3600<=t<=now+48*3600: continue
        mapping = ASSISTANT_HOURLY if t >= now-7200 else {'uv_index': 'uv_index'}
        row=normalized({key:(hours[key][i] if isinstance(hours.get(key),list) and i<len(hours[key]) else None) for key in mapping.values()},payload.get('hourly_units') or {},mapping)
        if 'pressure' in row:
            row['pressure_type'] = 'msl'
            snow = (row.get('snow_cm') or 0) > 0
            rain = (row.get('rain_mm') or 0) > 0
            showers = (row.get('showers_mm') or 0) > 0
            if snow and (rain or showers):
                row['precipitation_type'] = 'sleet'
            elif row.get('weather_code') not in WMO_PRECIPITATION and (snow or rain or showers):
                row['precipitation_type'] = 'snow' if snow else 'showers' if showers else 'rain'
        rows.append({'time':t,**row})
    rows.sort(key=lambda x:x['time'])
    result['_forecast_rows']=rows
    forecast_window(result, now)
    daily=payload.get('daily') or {}; result['daily']=[]
    for i,t in enumerate(daily.get('time') or []):
        def item(key):
            v=daily.get(key) or [];return number(v[i]) if i<len(v) else None
        result['daily'].append({'time':number(t),'sunrise':item('sunrise'),'sunset':item('sunset'),
                                'uv_index_max':item('uv_index_max')})
    result['units']={'temperature':'°C','apparent_temperature':'°C','wind_speed':'km/h','gusts':'km/h','pressure':'hPa',
                     'humidity':'%','rain_probability':'%','visibility':'m','wind_direction':'°'}
    result['status']=availability(result)
    result['field_sources']={k:'open-meteo' for k in FIELDS if result.get(k) is not None}
    result['raw_json']={'source':'open-meteo','observed_at':stamp,'timezone':result['timezone']}
    return result


def forecast_window(result, now=None):
    now=time.time() if now is None else now
    rows=result.get('_forecast_rows',result.get('hourly',[]))
    result['hourly']=[row for row in rows if row['time']>=now][:12]
    # Visibility/probability belong to an hourly forecast, never current observations.
    near=next(iter(result['hourly']),None)
    result['forecast_now']=near
    pressures=[r for r in result['hourly'][:4] if r.get('pressure') is not None]
    result['pressure_trend'] = ({'delta_hpa':round(pressures[-1]['pressure']-pressures[0]['pressure'],1),
                                'start':pressures[0]['time'],'end':pressures[-1]['time'],'kind':'forecast'}
                               if len(pressures)>=2 and pressures[-1]['time']>pressures[0]['time'] else None)


def availability(result):
    current=any(result.get(k) is not None for k in FIELDS)
    hours=result.get('hourly',[])
    complete=all(result.get(k) is not None for k in FIELDS) and len(hours)==12 and all(
        all(row.get(k) is not None for k in ['temperature','weather_code','wind_speed','rain_probability']) for row in hours)
    return 'ok' if complete else 'partial' if current or any(row.get('temperature') is not None for row in hours) else 'unavailable'


def public_result(result, *, keep_forecast=False):
    result=deepcopy(result)
    forecast_window(result)
    if not keep_forecast:
        result.pop('_forecast_rows',None)
    result.pop('_last_modified',None)
    result.pop('_expires',None)
    if result.get('status') in ['ok','partial']:
        result['status']=availability(result)
    return result


def unavailable(latitude, longitude, code):
    return {'status':'unavailable','source':'open-meteo','error_code':code,
            'raw_json':{'error':code},'hourly':[],'daily':[], 'cache':'none',
            'latitude':latitude,'longitude':longitude,'timezone':'UTC'}


async def fetch_open_meteo(latitude, longitude):
    params={'latitude':latitude,'longitude':longitude,'current':','.join((*FIELDS.values(), *ASSISTANT_CURRENT.values())),
            'hourly':','.join(ASSISTANT_HOURLY.values()),'daily':'sunrise,sunset,uv_index_max',
            'forecast_days':2,'forecast_hours':48,'past_hours':25,
            'timezone':'auto','timeformat':'unixtime','wind_speed_unit':'kmh'}
    async with httpx.AsyncClient(timeout=httpx.Timeout(3,connect=2.5), proxies=settings.WEATHER_HTTP_PROXY) as client:
        try:
            response = await asyncio.wait_for(client.get(settings.OPEN_METEO_API_URL.rstrip('/')+'/forecast',params=params), 3.5)
            response.raise_for_status()
            result = parse(response.json(),latitude,longitude)
            if result['status'] != 'unavailable':
                return result
            return unavailable(latitude,longitude,'no_data')
        except (asyncio.TimeoutError,httpx.HTTPError,ValueError,TypeError,AttributeError,KeyError) as exc:
            status = exc.response.status_code if isinstance(exc,httpx.HTTPStatusError) else None
            code = ('timeout' if isinstance(exc,(asyncio.TimeoutError,httpx.TimeoutException)) else
                    'rate_limited' if status==429 else 'upstream_unavailable')
            log.warning('weather_provider_failure source=open-meteo kind=%s status=%s',type(exc).__name__,status)
            return unavailable(latitude,longitude,code)


def remember(key, result):
    CACHE[key]=(time.monotonic(),deepcopy(result));CACHE.move_to_end(key)
    while len(CACHE)>128:CACHE.popitem(last=False)


def disk_cache(key, result=None):
    """Bounded, reconstructible weather cache; never touches the business DB."""
    if CACHE_DB is None:return None
    try:
        if result is None and not CACHE_DB.exists():return None
        with sqlite3.connect(CACHE_DB,timeout=.15) as db:
            db.execute('CREATE TABLE IF NOT EXISTS weather_cache (key TEXT PRIMARY KEY, saved REAL NOT NULL, payload TEXT NOT NULL)')
            cache_key=json.dumps(['complete-weather-v3',settings.OPEN_METEO_API_URL,*key])
            if result is not None:
                stamp=datetime.fromisoformat(result['retrieved_at']).timestamp()
                db.execute('INSERT OR REPLACE INTO weather_cache VALUES (?,?,?)',(cache_key,stamp,json.dumps(result,allow_nan=False)))
                db.execute('DELETE FROM weather_cache WHERE saved < ?',(time.time()-FORECAST_CACHE_SECONDS,))
                db.execute('DELETE FROM weather_cache WHERE key NOT IN (SELECT key FROM weather_cache ORDER BY saved DESC LIMIT 128)')
                return None
            row=db.execute('SELECT saved,payload FROM weather_cache WHERE key=?',(cache_key,)).fetchone()
            if row and 0<=time.time()-row[0]<FORECAST_CACHE_SECONDS:
                data=json.loads(row[1])
                if isinstance(data,dict) and (data.get('latitude'),data.get('longitude'))==key and data.get('source') in ('open-meteo','met-norway'):
                    forecast_window(data)
                    if availability(data)!='unavailable':return data
    except (OSError,sqlite3.Error,ValueError,TypeError,KeyError):
        log.warning('weather_cache_unavailable')
    return None


def cached_result(key):
    cached=CACHE.get(key)
    if not cached:return None
    data=cached[1]
    try:age=time.time()-datetime.fromisoformat(data['retrieved_at']).timestamp()
    except (KeyError,ValueError,TypeError):return None
    if not 0 <= age < FORECAST_CACHE_SECONDS:
        return None
    result = public_result(data, keep_forecast=True)
    if age >= MAX_CACHE_SECONDS or data.get('data_kind') == 'hourly_forecast':
        # A downloaded forecast is usable only within its own forecast hour.
        now = time.time()
        row = next((r for r in reversed(data.get('_forecast_rows', []))
                    if r['time'] <= now < r['time'] + 3600 and number(r.get('temperature')) is not None), None)
        if not row:
            if age >= MAX_CACHE_SECONDS or not result['hourly']:
                return None
            row = {}
        for field in (*FIELDS, *ASSISTANT_CURRENT, 'weather', 'pressure_type', 'uv_clear_sky',
                      'precipitation_type', 'weather_hazard'):
            result[field] = row.get(field)
        result.pop('city_reference',None)
        result.update(data_kind='hourly_forecast', observed_at=None, forecast_valid_at=row.get('time'))
        result['raw_json'] = {'source':data['source'],'data_kind':'hourly_forecast',
                              'forecast_valid_at':row.get('time'),'retrieved_at':data['retrieved_at']}
    if availability(result)=='unavailable':return None
    result['cache_age_seconds']=round(age)
    if age>=FRESH_SECONDS:
        result.update(status='stale',cache='stale')
    else:result['cache']='fresh'
    return result


def failure_for(key):
    row=FAILURES.get(key)
    if row and time.monotonic()-row[0]<row[2]:
        result=deepcopy(row[1]);result['retry_after_seconds']=max(1,math.ceil(row[2]-(time.monotonic()-row[0])));return result
    FAILURES.pop(key,None)
    return None


def detail_coverage(data):
    """Compare available fields without fabricating or mixing provider periods."""
    rows = data.get('_forecast_rows', data.get('hourly', []))
    return (sum(number(data.get(key)) is not None for key in FIELDS)
            + sum(any(number(row.get(key)) is not None for row in rows)
                  for key in ('gusts', 'rain_probability', 'visibility', 'apparent_temperature'))
            + int(any(number(row.get('sunrise')) is not None and number(row.get('sunset')) is not None
                      for row in data.get('daily', []))))


async def refresh(key):
    try:
        previous = CACHE.get(key)
        backup = previous[1] if previous and previous[1].get('source') == 'met-norway' else None
        primary = asyncio.create_task(fetch_open_meteo(*key))
        tasks = {primary}
        result = unavailable(*key, 'upstream_unavailable')
        primary_status = 'pending'
        fallback_status = 'not_requested'
        rate_limited = False
        async def fallback():
            try:
                return await asyncio.wait_for(fetch_forecast(*key, previous=backup), 6.5)
            except (httpx.HTTPError, OSError, asyncio.TimeoutError, ValueError, TypeError, KeyError, AttributeError):
                return unavailable(*key, 'fallback_unavailable')
        try:
            done, _ = await asyncio.wait(tasks, timeout=PRIMARY_HEADSTART)
            if primary in done:
                result = primary.result(); primary_status = result['status']; tasks.remove(primary)
                rate_limited = result.get('error_code') == 'rate_limited'
            if not done or availability(result) == 'unavailable':
                fallback_status = 'pending'
                tasks.add(asyncio.create_task(fallback()))
                while tasks:
                    done, tasks = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
                    # Process all completed providers. A quick partial fallback must not
                    # cancel the primary while it is still inside its bounded timeout.
                    for task in sorted(done, key=lambda task: task is primary):
                        value = task.result()
                        if task is primary:
                            primary_status = value['status']; rate_limited = value.get('error_code') == 'rate_limited'
                        else: fallback_status = value['status']
                        if availability(value) != 'unavailable':
                            if availability(result) == 'unavailable' or detail_coverage(value) >= detail_coverage(result):
                                result = value
                    if availability(result) != 'unavailable' and primary not in tasks:
                        break
        finally:
            for task in tasks: task.cancel()
            if tasks: await asyncio.gather(*tasks, return_exceptions=True)
        result['provider_status'] = {'open_meteo': primary_status, 'met_norway': fallback_status}
        if rate_limited and availability(result) == 'unavailable': result['error_code'] = 'rate_limited'
        if availability(result)!='unavailable':
            result.update(cache='live',status=availability(result))
            result.setdefault('retrieved_at',datetime.now(timezone.utc).isoformat())
            if primary_status == 'unavailable' and result is backup:
                cooldown = min(300, max(RETRY_SECONDS, result.get('_expires', 0)-time.time()))
                FAILURES[key] = (time.monotonic(), unavailable(*key,'refresh_deferred'), cooldown)
                return cached_result(key) or unavailable(*key,'no_valid_period')
            remember(key,result);FAILURES.pop(key,None)
            await asyncio.to_thread(disk_cache,key,result)
            response = cached_result(key)
            if response:
                if response['cache'] == 'fresh':
                    response['cache'] = 'live'
                else:
                    response['retry_after_seconds'] = max(60, round(result.get('_expires',0)-time.time()))
                return response
            return unavailable(*key, 'no_valid_period')
    except asyncio.CancelledError:raise
    except Exception as exc:
        log.warning('weather_refresh_failure kind=%s',type(exc).__name__)
        result=unavailable(*key,'timeout' if isinstance(exc,asyncio.TimeoutError) else 'upstream_unavailable')
    # Keep the last success intact; failed refreshes never reset its original age.
    cooldown=120 if result.get('error_code')=='rate_limited' else RETRY_SECONDS
    result['retry_after_seconds']=cooldown
    FAILURES[key]=(time.monotonic(),deepcopy(result),cooldown);FAILURES.move_to_end(key)
    while len(FAILURES)>128:FAILURES.popitem(last=False)
    cached=cached_result(key)
    if cached:
        cached.update(status='stale',cache='stale',error_code='refresh_failed',retry_after_seconds=cooldown)
        return cached
    return result


async def restore_snapshot(key):
    try:
        saved = await asyncio.to_thread(disk_cache, key)
        if saved and key not in CACHE:
            remember(key, saved)
    finally:
        RESTORES.pop(key, None)


def start_refresh(key):
    task=INFLIGHT.get(key)
    if task is None:
        # Protect the small host under many distinct requests without serializing cities.
        if len(INFLIGHT)>=8:return None
        task=asyncio.create_task(refresh(key));INFLIGHT[key]=task
        def done(finished):
            if INFLIGHT.get(key) is finished:INFLIGHT.pop(key,None)
        task.add_done_callback(done)
    return task


async def _current_weather(latitude,longitude,precise=False):
    if any(number(v) is None for v in [latitude,longitude]) or not -90<=latitude<=90 or not -180<=longitude<=180:
        raise ValueError('Invalid coordinates')
    # Retain exact requested coordinates. precise is a legacy flag; both paths use the same provider.
    key=(float(latitude),float(longitude))
    cached=cached_result(key)
    if cached is None and key not in INFLIGHT and key not in CACHE and not failure_for(key):
        restore = RESTORES.get(key)
        if restore is None:
            if len(RESTORES) >= 8:
                return unavailable(*key, 'busy')
            restore = asyncio.create_task(restore_snapshot(key))
            RESTORES[key] = restore
        await asyncio.shield(restore)
        cached = cached_result(key)
    failure=failure_for(key)
    if cached:
        if cached['cache']=='stale':
            if failure:cached.update(error_code='refresh_failed',retry_after_seconds=failure.get('retry_after_seconds',RETRY_SECONDS))
            else:cached['refreshing']=start_refresh(key) is not None
        return cached
    if failure:return public_result(failure)
    task=start_refresh(key)
    if task is None:return unavailable(*key,'busy')
    try:
        # One visitor leaving must not cancel the request shared by other visitors.
        return deepcopy(await asyncio.wait_for(asyncio.shield(task),REQUEST_BUDGET))
    except asyncio.TimeoutError:return {**unavailable(*key,'refreshing'), 'refreshing':True, 'retry_after_seconds':3}


async def current_weather(latitude, longitude, precise=False, *, home_assistant=False):
    start=time.monotonic()
    result=await _current_weather(latitude,longitude,precise=precise)
    elapsed=round(time.monotonic()-start,3)
    METRICS['requests']+=1
    METRICS['status:'+str(result.get('status'))]+=1
    METRICS['source:'+str(result.get('source'))]+=1
    METRICS['cache:'+str(result.get('cache'))]+=1
    LATENCIES.append(elapsed)
    rows = result.pop('_forecast_rows', result.get('hourly', []))
    if home_assistant and result.get('status') != 'unavailable':
        result['assistant'] = summarize(result, rows, time.time())
    return result
