"""UTC storage and explicit local calendar boundaries; never rewrite legacy rows."""
from datetime import datetime, time, timezone
from zoneinfo import ZoneInfo

LOCAL = ZoneInfo('Asia/Shanghai')

def aware_utc(value):
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)

def naive_utc(value):
    return aware_utc(value).replace(tzinfo=None)

def local_date(value):
    return aware_utc(value).astimezone(LOCAL).date()

def midnight(day):
    return datetime.combine(day, time.min, tzinfo=LOCAL).astimezone(timezone.utc).replace(tzinfo=None)

def filter_time(value):
    # Legacy date pickers send local wall-clock values without an offset.
    return value.replace(tzinfo=LOCAL).astimezone(timezone.utc).replace(tzinfo=None) if value.tzinfo is None else naive_utc(value)
