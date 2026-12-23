"""Normalize provider time windows and evaluate the homepage weather summary."""
from datetime import datetime, timedelta
import math
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.services import weather_assistant_rules as rules

# WMO weather codes. Freezing rain/drizzle and thunderstorms retain their hazards.
WMO_PRECIPITATION = {
    51: 'drizzle', 53: 'drizzle', 55: 'drizzle', 56: 'freezing_rain', 57: 'freezing_rain',
    61: 'rain', 63: 'rain', 65: 'rain', 66: 'freezing_rain', 67: 'freezing_rain',
    71: 'snow', 73: 'snow', 75: 'snow', 77: 'snow',
    80: 'showers', 81: 'showers', 82: 'showers', 85: 'snow', 86: 'snow',
    95: 'thunder', 96: 'hail', 99: 'hail',
}
WMO_DANGER = {56: 'ice', 57: 'ice', 65: 'heavy_rain', 66: 'ice', 67: 'ice',
              75: 'heavy_snow', 82: 'heavy_rain', 86: 'heavy_snow',
              95: 'thunder', 96: 'thunder_hail', 99: 'thunder_hail'}
HAZARD_ORDER = ('thunder_hail', 'thunder', 'ice', 'heavy_rain', 'heavy_snow',
                'strong_wind', 'strong_gusts', 'very_low_visibility', 'extreme_cold', 'extreme_heat')
PRESSURE_TYPES = {'msl', 'surface'}


def metric(row, field, minimum=None, maximum=None):
    value = row.get(field)
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    if (minimum is not None and value < minimum) or (maximum is not None and value > maximum):
        return None
    return value


def timestamp(value):
    try:
        date = datetime.fromisoformat(value)
        return date.timestamp() if date.tzinfo else None
    except (TypeError, ValueError, OverflowError):
        return None


def precipitation_type(row):
    explicit = row.get('precipitation_type')
    if explicit:
        return explicit
    code = WMO_PRECIPITATION.get(row.get('weather_code'))
    if code:
        return code
    weather = row.get('weather') or ''
    for token, kind in (('雷', 'thunder'), ('冻雨', 'freezing_rain'), ('雨夹雪', 'sleet'),
                        ('雪', 'snow'), ('毛毛雨', 'drizzle'), ('雨', 'rain')):
        if token in weather:
            return kind
    return None


def weather_hazard(row):
    code = WMO_DANGER.get(row.get('weather_code'))
    if code:
        return code
    kind = precipitation_type(row)
    if kind in ('thunder', 'hail', 'freezing_rain'):
        return {'thunder': 'thunder', 'hail': 'thunder_hail', 'freezing_rain': 'ice'}[kind]
    return row.get('weather_hazard')


def weather_known(row):
    return bool(row.get('weather') and row['weather'] != '天气状态未提供')


def forecast_periods(rows, source, now):
    """Keep whole provider bins that intersect the rolling window."""
    end = now + rules.FORECAST_HOURS * rules.HOUR
    for stamp, row in sorted(rows.items()):
        start = stamp if source == 'met-norway' else stamp - rules.HOUR
        if start < end and start + rules.HOUR > now:
            yield start, start + rules.HOUR, row


def precipitation_summary(periods, now):
    end = now + rules.FORECAST_HOURS * rules.HOUR
    cursor = now
    incomplete = False
    intervals = []
    for start, stop, row in periods:
        kind = precipitation_type(row)
        probability = metric(row, 'rain_probability', 0, 100)
        amount = metric(row, 'precipitation_mm', 0)
        hazard = weather_hazard(row)
        incomplete |= start > cursor or (probability is None and amount is None and not kind)
        cursor = max(cursor, stop)
        signal = kind or (amount is not None and amount > 0) or (
            probability is not None and probability >= rules.PRECIP_DISPLAY_PROBABILITY)
        if not signal:
            continue
        if not intervals or intervals[-1]['end'] != start:
            intervals.append({'start': start, 'end': start, 'types': [], 'hazards': [],
                              'max_probability': None, 'max_hourly_mm': None, 'total_mm': 0,
                              'confirmed_signal': False})
        item = intervals[-1]
        item['end'] = stop
        item['confirmed_signal'] |= bool(kind or (amount is not None and amount > 0))
        if kind and kind not in item['types']:
            item['types'].append(kind)
        if not hazard and amount is not None and amount >= rules.PRECIP_DANGER_HOURLY_MM:
            hazard = 'heavy_precipitation'
        if hazard and hazard not in item['hazards']:
            item['hazards'].append(hazard)
        if probability is not None:
            item['max_probability'] = max(item['max_probability'] or 0, probability)
        if amount is not None:
            item['max_hourly_mm'] = max(item['max_hourly_mm'] or 0, amount)
        # Preserve whole-hour values; an overlapping boundary bin is never prorated.
        if amount is None or item['total_mm'] is None:
            item['total_mm'] = None
        else:
            item['total_mm'] = round(item['total_mm'] + amount, 2)
    incomplete |= cursor < end
    return {'intervals': intervals, 'incomplete': incomplete,
            'continuous': not incomplete and len(intervals) == 1
            and intervals[0]['start'] <= now and intervals[0]['end'] >= end}


def pressure_trend(data, rows, valid_at):
    kind = data.get('pressure_type')
    current = metric(data, 'pressure', 0)
    if current is None or kind not in PRESSURE_TYPES or valid_at is None:
        return None
    target = valid_at + rules.PRESSURE_HOURS * rules.HOUR
    def reading(row):
        return metric(row, 'pressure', 0) if row.get('pressure_type') == kind else None
    endpoint = reading(rows.get(target, {}))
    interpolated = False
    if target not in rows:
        before = max((stamp for stamp in rows if stamp < target), default=None)
        after = min((stamp for stamp in rows if stamp > target), default=None)
        if before is None or after is None or after - before != rules.HOUR:
            return None
        low, high = reading(rows[before]), reading(rows[after])
        if low is None or high is None:
            return None
        endpoint = low + (high - low) * (target - before) / rules.HOUR
        interpolated = True
    if endpoint is None:
        return None
    delta = round(endpoint - current, 1)
    direction = 'steady' if abs(delta) < rules.PRESSURE_STEADY_HPA else 'up' if delta > 0 else 'down'
    return {'delta_hpa': delta, 'start': valid_at, 'end': target, 'direction': direction,
            'type': kind, 'interpolated': interpolated}


def uv_level(index):
    if index is None:
        return None
    for limit, level in ((rules.UV_PROTECTION, 'low'), (rules.UV_STRONG, 'moderate'),
                         (rules.UV_AVOID_MIDDAY, 'high'), (rules.UV_EXTREME, 'very_high')):
        if index < limit:
            return level
    return 'extreme'


def uv_summary(data, rows, day_start, day_end, now):
    current = metric(data, 'uv_index', 0)
    clear_sky = metric(data, 'uv_clear_sky', 0)
    intervals = []
    upcoming = []
    for stamp, row in sorted(rows.items()):
        # The cloud-adjusted hourly UVI is a mean over the preceding hour.
        start, stop = max(day_start, stamp - rules.HOUR), min(day_end, stamp)
        index = metric(row, 'uv_index', 0)
        if index is None:
            continue
        if stamp > now and stamp - rules.HOUR < now + rules.FORECAST_HOURS * rules.HOUR:
            upcoming.append(index)
        if stop <= start or index < rules.UV_PROTECTION:
            continue
        if not intervals or intervals[-1]['end'] != start:
            intervals.append({'start': start, 'end': start, 'peak': index})
        item = intervals[-1]
        item['end'], item['peak'] = stop, max(item['peak'], index)
    if current is not None:
        upcoming.append(current)
    peak = max(upcoming, default=None)
    focus = next((row for row in intervals if row['end'] > now and row['peak'] >= rules.UV_STRONG), None)
    return {'current': current, 'level': uv_level(current), 'clear_sky': clear_sky,
            'intervals': intervals, 'upcoming_peak': peak, 'upcoming_level': uv_level(peak), 'focus': focus}


def valid_until(data, valid_at):
    fetched = timestamp(data.get('retrieved_at'))
    if fetched is None or valid_at is None:
        return None
    deadlines = [fetched + rules.MAX_DATA_AGE, valid_at + rules.MAX_CURRENT_AGE]
    if data.get('source') == 'met-norway':
        model = timestamp(data.get('model_updated_at'))
        if model is not None:
            deadlines.append(model + rules.MAX_FALLBACK_MODEL_AGE)
    return min(deadlines)


def assessment(data, periods, rain, uv, trend, visibility, valid_at, now):
    danger, caution = {}, {}
    def record(target, key, period=None):
        if not key:
            return
        item = target.setdefault(key, {'code': key, 'start': period[0] if period else None,
                                       'end': period[1] if period else None})
        if target is not danger:
            return
        windows = item.setdefault('periods', [])
        if period is None:
            item['current'] = True
        elif windows and windows[-1]['end'] == period[0]:
            windows[-1]['end'] = period[1]
        else:
            windows.append({'start': period[0], 'end': period[1]})

    for row, period in [(data, None), *((row, (start, end)) for start, end, row in periods)]:
        record(danger, weather_hazard(row), period)
        for key, caution_limit, danger_limit, caution_code, danger_code in (
            ('wind_speed', rules.WIND_CAUTION_KMH, rules.WIND_DANGER_KMH, 'wind', 'strong_wind'),
            ('gusts', rules.GUST_CAUTION_KMH, rules.GUST_DANGER_KMH, 'gusts', 'strong_gusts'),
        ):
            value = metric(row, key, 0)
            if value is not None and value >= caution_limit:
                record(danger if value >= danger_limit else caution,
                       danger_code if value >= danger_limit else caution_code, period)
        visible = metric(row, 'visibility', 0)
        if visible is not None and visible < rules.VISIBILITY_CAUTION_M:
            severe = visible < rules.VISIBILITY_DANGER_M
            record(danger if severe else caution, 'very_low_visibility' if severe else 'low_visibility', period)

    for window in rain['intervals']:
        period = (window['start'], window['end'])
        amount = window['max_hourly_mm']
        if 'heavy_precipitation' in window['hazards']:
            record(danger, 'heavy_precipitation', period)
        if window['confirmed_signal'] or (window['max_probability'] or 0) >= rules.PRECIP_CAUTION_PROBABILITY:
            record(caution, 'wet', period)
        if amount is not None and amount >= rules.PRECIP_CAUTION_HOURLY_MM:
            record(caution, 'substantial_rain', period)

    temps = [v for field in ('temperature', 'apparent_temperature') if (v := metric(data, field)) is not None]
    if temps and min(temps) < rules.COLD_CAUTION_C:
        severe = min(temps) <= rules.COLD_DANGER_C
        record(danger if severe else caution, 'extreme_cold' if severe else 'cold')
    if temps and max(temps) >= rules.HEAT_CAUTION_C:
        severe = max(temps) >= rules.HEAT_DANGER_C
        record(danger if severe else caution, 'extreme_heat' if severe else 'heat')
    if uv['upcoming_peak'] is not None and uv['upcoming_peak'] >= rules.UV_STRONG:
        record(caution, 'uv')
    if trend and abs(trend['delta_hpa']) >= rules.PRESSURE_CAUTION_HPA:
        record(caution, 'pressure_change')
    if precipitation_type(data):
        record(caution, 'wet')
    if data.get('weather') == '雾':
        record(caution, 'low_visibility')

    deadline = valid_until(data, valid_at)
    expired = (data.get('status') == 'stale' or data.get('cache') == 'stale'
               or (deadline is not None and deadline <= now))
    missing = []
    for field, label in (('wind_speed', '风速'), ('gusts', '阵风')):
        if metric(data, field, 0) is None:
            missing.append(label)
    precipitation = metric(data, 'precipitation_mm', 0)
    probability = metric(data, 'rain_probability', 0, 100)
    if precipitation is None and probability is None and not weather_known(data) and rain['incomplete']:
        missing.append('降水')
    if precipitation is not None and precipitation >= rules.PRECIP_DANGER_HOURLY_MM:
        record(danger, 'heavy_precipitation')
    elif precipitation is not None and precipitation > 0 or probability is not None and probability >= rules.PRECIP_CAUTION_PROBABILITY:
        record(caution, 'wet')
    if expired:
        record(caution, 'expired')
    elif deadline is None or valid_at is None or valid_at > now:
        record(caution, 'time_unknown')
    if rain['incomplete'] or any(metric(row, 'wind_speed', 0) is None or metric(row, 'gusts', 0) is None for _, _, row in periods):
        record(caution, 'forecast_partial')
    if missing:
        record(caution, 'incomplete')
    hazards = sorted(danger.values(), key=lambda item: HAZARD_ORDER.index(item['code'])
                     if item['code'] in HAZARD_ORDER else len(HAZARD_ORDER))
    if hazards:
        state, primary = 'avoid', [item['code'] for item in hazards[:2]]
    elif missing:
        state, primary = 'unknown', ['incomplete']
    elif caution:
        state, primary = 'caution', list(caution)[:2]
    else:
        state, primary = 'good', ['calm']
    return {'state': state, 'primary': primary, 'hazards': hazards,
            'reasons': [*hazards, *caution.values()], 'valid_until': deadline, 'missing': missing,
            'basis': {'wind_speed': metric(data, 'wind_speed', 0), 'gusts': metric(data, 'gusts', 0),
                      'precipitation_mm': precipitation, 'rain_probability': probability, 'weather': data.get('weather')}}


def clothing(data, rain, uv, periods):
    feels = metric(data, 'apparent_temperature')
    temperature = feels if feels is not None else metric(data, 'temperature')
    band = None if temperature is None else next(
        (key for upper, key in rules.CLOTHING_BANDS if temperature < upper), 'very_hot')
    extras = []
    rows = [data, *(row for _, _, row in periods)]
    if any((metric(row, 'gusts', 0) or 0) >= rules.GUST_CAUTION_KMH
           or (metric(row, 'wind_speed', 0) or 0) >= rules.WIND_CAUTION_KMH for row in rows):
        extras.append('wind')
    if rain['intervals'] or precipitation_type(data):
        extras.append('wet')
    if temperature is not None and temperature < 10:
        extras.append('cold')
    if temperature is not None and temperature >= 30:
        extras.append('heat')
    if uv['upcoming_peak'] is not None and uv['upcoming_peak'] >= rules.UV_PROTECTION:
        extras.append('uv')
    return {'band': band, 'extras': extras, 'uses_air_temperature': feels is None and temperature is not None}


def summarize(data, rows, now):
    """Return only compact values, time spans and rule identifiers for the homepage."""
    source = data.get('source')
    zone = 'Asia/Shanghai' if source == 'met-norway' else data.get('timezone') or 'UTC'
    try:
        local = datetime.fromtimestamp(now, ZoneInfo(zone))
    except (ValueError, ZoneInfoNotFoundError):
        zone = 'UTC'
        local = datetime.fromtimestamp(now, ZoneInfo(zone))
    midnight = local.replace(hour=0, minute=0, second=0, microsecond=0)
    day_start, day_end = midnight.timestamp(), (midnight + timedelta(days=1)).timestamp()
    daily = next((row for row in data.get('daily', []) if any(
        day_start <= stamp < day_end for key in ('sunrise', 'sunset', 'time')
        if (stamp := metric(row, key)) is not None)), {})
    hourly = {stamp: row for row in rows if (stamp := metric(row, 'time')) is not None}
    periods = list(forecast_periods(hourly, source, now))
    rain = precipitation_summary(periods, now)
    uv = uv_summary(data, hourly, day_start, day_end, now)
    uv['daily_max'] = metric(daily, 'uv_index_max', 0)
    forecast_current = data.get('data_kind') == 'hourly_forecast'
    valid_at = metric(data, 'forecast_valid_at' if forecast_current else 'observed_at')
    trend = pressure_trend(data, hourly, valid_at)
    visibility = metric(data, 'visibility', 0)
    visibility_at = valid_at if visibility is not None else None
    if visibility is None:
        for stamp, row in sorted(hourly.items()):
            if now <= stamp < now + rules.HOUR and (sample := metric(row, 'visibility', 0)) is not None:
                visibility, visibility_at = sample, stamp
                break
    return {'timezone': zone, 'is_day': metric(data, 'is_day', 0, 1),
            'rain': rain, 'uv': uv, 'pressure_type': data.get('pressure_type'),
            'pressure_trend': trend, 'visibility': visibility, 'visibility_at': visibility_at,
            'sunrise': metric(daily, 'sunrise'), 'sunset': metric(daily, 'sunset'),
            'assessment': assessment(data, periods, rain, uv, trend, visibility, valid_at, now),
            'clothing': clothing(data, rain, uv, periods), 'warning_coverage': 'unsupported'}
