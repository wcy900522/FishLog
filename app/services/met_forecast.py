"""MET Norway Locationforecast complete, normalized to the site's hourly fields."""
from datetime import datetime, timezone
import asyncio
import math
from zoneinfo import ZoneInfo
from email.utils import parsedate_to_datetime
import time

import httpx
from app.core.config import settings

URL = 'https://api.met.no/weatherapi/locationforecast/2.0/complete'
HEADERS = {'User-Agent': 'AnglrLog/1.0 (https://www.anglrlog.com)'}


def condition(symbol):
    name = symbol.split('_')[0]
    if 'thunder' in name:
        return '雷暴'
    if 'sleet' in name:
        return '雨夹雪'
    if 'snow' in name:
        return '雪'
    if 'rain' in name:
        return '雨'
    return {'clearsky': '晴', 'fair': '少云', 'partlycloudy': '多云',
            'cloudy': '阴', 'fog': '雾'}.get(name)


def precipitation(symbol):
    name = symbol.split('_')[0]
    if 'thunder' in name:
        return 'thunder', 'thunder'
    if 'sleet' in name:
        return 'sleet', None
    if 'snow' in name:
        return 'snow', 'heavy_snow' if 'heavy' in name else None
    if 'rain' in name:
        return ('showers' if 'showers' in name else 'rain'), 'heavy_rain' if 'heavy' in name else None
    return None, None


def parse_forecast(payload, latitude, longitude, now):
    props = payload['properties']
    meta = props['meta']
    units = meta['units']
    variables = {
        'temperature': ('air_temperature', 'celsius', 1),
        'apparent_temperature': ('apparent_air_temperature', 'celsius', 1),
        'gusts': ('wind_speed_of_gust', 'm/s', 3.6),
        'humidity': ('relative_humidity', '%', 1),
        'pressure': ('air_pressure_at_sea_level', 'hPa', 1),
        'wind_direction': ('wind_from_direction', 'degrees', 1),
        'wind_speed': ('wind_speed', 'm/s', 3.6),
        'uv_clear_sky': ('ultraviolet_index_clear_sky', '1', 1),
    }
    rows = []
    for item in props['timeseries']:
        stamp = datetime.fromisoformat(item['time'].replace('Z', '+00:00')).timestamp()
        if not now - 3600 < stamp <= now + 48 * 3600:
            continue
        details = item['data']['instant']['details']
        row = {'time': stamp, 'pressure_type': 'msl'}
        for key, (field, unit, factor) in variables.items():
            value = details.get(field)
            row[key] = round(value * factor, 2) if isinstance(value, (int,float)) and not isinstance(value, bool) and math.isfinite(value) and units.get(field) == unit else None
        period = item['data'].get('next_1_hours', {})
        symbol = period.get('summary', {}).get('symbol_code') or ''
        row['weather'] = condition(symbol)
        row['precipitation_type'], row['weather_hazard'] = precipitation(symbol)
        amount = period.get('details', {}).get('precipitation_amount')
        row['precipitation_mm'] = (amount if isinstance(amount, (int, float))
            and not isinstance(amount, bool) and math.isfinite(amount)
            and units.get('precipitation_amount') == 'mm' and amount >= 0 else None)
        # Only a probability for the same one-hour interval can fill this field.
        probability = period.get('details', {}).get('probability_of_precipitation')
        row['rain_probability'] = (probability if isinstance(probability, (int, float))
            and not isinstance(probability, bool) and math.isfinite(probability)
            and units.get('probability_of_precipitation') == '%' and 0 <= probability <= 100 else None)
        rows.append(row)
    rows.sort(key=lambda row: row['time'])
    if not rows or not any(row['temperature'] is not None for row in rows):
        raise ValueError('No valid forecast periods')
    current = next((row for row in reversed(rows) if row['time'] <= now), {})
    result = {k: current.get(k) for k in (*variables, 'weather', 'weather_hazard',
                                        'precipitation_type', 'pressure_type')}
    result.update(source='met-norway', data_kind='hourly_forecast', observed_at=None,
                  forecast_valid_at=current.get('time'), model_updated_at=meta['updated_at'],
                  timezone='UTC', latitude=latitude, longitude=longitude, daily=[],
                  retrieved_at=datetime.fromtimestamp(now, timezone.utc).isoformat(),
                  _forecast_rows=rows, hourly=rows, status='partial',
                  field_sources={k:'met-norway' for k in variables if current.get(k) is not None},
                  units={'temperature':'°C','apparent_temperature':'°C','gusts':'km/h','rain_probability':'%',
                         'humidity':'%','pressure':'hPa','wind_speed':'km/h','wind_direction':'°'})
    result['raw_json'] = {k:result[k] for k in ('source','data_kind','forecast_valid_at','model_updated_at')}
    return result


async def solar_day(client, latitude, longitude, now):
    """One-day astronomical times from the same provider; failure stays explicit."""
    date = datetime.fromtimestamp(now, ZoneInfo('Asia/Shanghai')).date().isoformat()
    try:
        response = await asyncio.wait_for(client.get(
            'https://api.met.no/weatherapi/sunrise/3.0/sun',
            params={'lat':f'{latitude:.4f}', 'lon':f'{longitude:.4f}', 'date':date, 'offset':'+08:00'},
            headers=HEADERS), 2.5)
        response.raise_for_status()
        props = response.json()['properties']
        def stamp(name):
            value = props.get(name, {}).get('time')
            return datetime.fromisoformat(value.replace('Z','+00:00')).timestamp() if value else None
        return [{'time':datetime.fromisoformat(date+'T00:00:00+08:00').timestamp(),
                 'sunrise':stamp('sunrise'), 'sunset':stamp('sunset')}]
    except (asyncio.TimeoutError,httpx.HTTPError,ValueError,TypeError,KeyError,AttributeError):
        return []


async def fetch_forecast(latitude, longitude, previous=None):
    now = time.time()
    if previous and previous.get('_expires', 0) > now:
        return previous
    headers = dict(HEADERS)
    if previous and previous.get('_last_modified'):
        headers['If-Modified-Since'] = previous['_last_modified']
    async with httpx.AsyncClient(timeout=httpx.Timeout(6, connect=4), follow_redirects=True, proxies=settings.WEATHER_HTTP_PROXY) as client:
        sun_task = asyncio.create_task(solar_day(client, latitude, longitude, now))
        try:
            response = await client.get(URL, params={'lat':f'{latitude:.4f}', 'lon':f'{longitude:.4f}'}, headers=headers)
            daily = await sun_task
        finally:
            if not sun_task.done():
                sun_task.cancel()
                await asyncio.gather(sun_task, return_exceptions=True)
    now = time.time()
    if response.status_code == 304 and previous:
        result = dict(previous)
    else:
        response.raise_for_status()
        result = parse_forecast(response.json(), latitude, longitude, now)
    result['daily'] = daily or result.get('daily', [])
    result['_last_modified'] = response.headers.get('last-modified') or result.get('_last_modified')
    try:
        result['_expires'] = parsedate_to_datetime(response.headers['expires']).timestamp()
    except (KeyError, ValueError, TypeError):
        result['_expires'] = now + 900
    return result
