from __future__ import annotations

import asyncio
import math
import json
import sqlite3
from pathlib import Path
from zoneinfo import ZoneInfo
import time
from collections import OrderedDict
from datetime import date as date_type, datetime, timezone
from typing import Any

import httpx

from app.core.config import settings


MARINE_REGIONS: dict[str, dict[str, Any]] = {
    "huanghua": {"name": "黄骅沿海", "province": "河北", "sea": "渤海", "latitude": 38.32, "longitude": 117.65},
    "caofeidian": {"name": "曹妃甸", "province": "河北", "sea": "渤海", "latitude": 39.16, "longitude": 118.95},
    "qinhuangdao": {"name": "秦皇岛", "province": "河北", "sea": "渤海", "latitude": 39.86, "longitude": 119.57},
    "huludao": {"name": "葫芦岛", "province": "辽宁", "sea": "渤海", "latitude": 40.73, "longitude": 120.98},
    "jinzhou": {"name": "锦州湾", "province": "辽宁", "sea": "渤海", "latitude": 40.78, "longitude": 121.10},
    "panjin": {"name": "辽东湾", "province": "辽宁", "sea": "渤海", "latitude": 40.72, "longitude": 121.90},
    "yingkou": {"name": "营口·鲅鱼圈", "province": "辽宁", "sea": "渤海", "latitude": 40.27, "longitude": 122.18},

}

_cache: OrderedDict[tuple, tuple[float, dict[str, Any]]] = OrderedDict()
_CACHE_SECONDS = 1800
_CACHE_LIMIT = 128
_LOCK_BUCKETS = 8
_locks: dict[int, asyncio.Lock] = {}
_TIDE_DB = Path(__file__).resolve().parents[2] / "tide_cache.sqlite"


def grid_distance(latitude: float, longitude: float, payload: dict | None) -> float | None:
    """Distance to the returned model grid, not distance to a coastline."""
    if not payload:
        return None
    lat, lon = payload.get('latitude'), payload.get('longitude')
    if any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) for v in (lat, lon)):
        return None
    if not -90 <= lat <= 90 or not -180 <= lon <= 180:
        return None
    a, b = math.radians(latitude), math.radians(lat)
    delta = math.radians(lon - longitude)
    h = math.sin((b - a) / 2) ** 2 + math.cos(a) * math.cos(b) * math.sin(delta / 2) ** 2
    return round(6371 * 2 * math.asin(math.sqrt(max(0, min(1, h)))), 1)


def normalize_value(value: Any, unit: str | None, field: str) -> float | None:
    """Use the response units, since providers may ignore a requested unit."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    if field in {"ocean_current_velocity", "wind_speed_10m", "wind_gusts_10m"}:
        factor = {"m/s": 1, "km/h": 1 / 3.6, "kn": 0.514444, "mph": 0.44704}.get(unit)
        return round(value * factor, 4) if factor is not None else None
    return value


class MarineService:
    @staticmethod
    def region(region_id: str) -> dict[str, Any]:
        if region_id not in MARINE_REGIONS:
            raise ValueError("Marine region not found")
        return {"id": region_id, **MARINE_REGIONS[region_id]}

    @staticmethod
    def regions() -> list[dict[str, Any]]:
        return [{"id": key, **value} for key, value in MARINE_REGIONS.items()]

    @staticmethod
    async def forecast(region_id: str, days: int = 3) -> dict[str, Any]:
        if region_id not in MARINE_REGIONS:
            raise ValueError("Unknown marine region")
        days = max(1, min(int(days), 3))
        return await MarineService._cached((region_id, days), lambda: MarineService._fetch(region_id, days))

    @staticmethod
    async def forecast_at(latitude: float, longitude: float, days: int = 3) -> dict[str, Any]:
        if (any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) for v in (latitude, longitude))
                or not -90 <= latitude <= 90 or not -180 <= longitude <= 180):
            raise ValueError('Invalid coordinates')
        # Roughly kilometre precision is enough for regional model forecasts.
        latitude, longitude = round(latitude, 2), round(longitude, 2)
        days = max(1, min(int(days), 3))
        region = {'id': 'current_position', 'name': '当前位置附近', 'latitude': latitude, 'longitude': longitude}
        return await MarineService._cached(
            ('position', latitude, longitude, days),
            lambda: MarineService._fetch_point(region, days, check_distance=True),
        )

    @staticmethod
    async def tide(place: dict[str, Any], user_id: int, date: date_type | None = None, days: int = 3) -> dict[str, Any]:
        """Fetch a real WorldTides prediction when the server key is configured."""
        latitude, longitude = place.get("latitude"), place.get("longitude")
        if (any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v)
                for v in (latitude, longitude)) or not -90 <= latitude <= 90 or not -180 <= longitude <= 180):
            raise ValueError("Invalid coordinates")
        days = max(1, min(int(days), 7))
        today = datetime.now(ZoneInfo("Asia/Shanghai")).date()
        requested_date = date or today
        if requested_date != today:
            raise ValueError("Only forecasts starting today are supported")
        place = {**place, "latitude": round(latitude, 2), "longitude": round(longitude, 2)}
        key = json.dumps([user_id, place["latitude"], place["longitude"], str(today), days])
        if not settings.WORLDTIDES_API_KEY:
            return {"status": "unconfigured", "message": "潮汐服务尚未配置。"}
        # Persist per-user results and reservations so restarts cannot spend the trial again.
        async with _locks.setdefault(hash(key) % _LOCK_BUCKETS, asyncio.Lock()):
            with sqlite3.connect(_TIDE_DB, timeout=5) as db:
                db.execute("CREATE TABLE IF NOT EXISTS tide_cache (key TEXT PRIMARY KEY, payload TEXT)")
                db.execute("CREATE TABLE IF NOT EXISTS tide_requests (user_id INTEGER, day TEXT)")
                db.execute("BEGIN IMMEDIATE")
                cached = db.execute("SELECT payload FROM tide_cache WHERE key=?", (key,)).fetchone()
                if cached:
                    saved = json.loads(cached[0])
                    if saved.get("status") == "ok" or time.time() < saved.get("retry_after", 0):
                        return saved
                total = db.execute("SELECT count(*) FROM tide_requests").fetchone()[0]
                daily = db.execute("SELECT count(*) FROM tide_requests WHERE user_id=? AND day=?", (user_id, str(today))).fetchone()[0]
                if total >= 40:
                    return {"status": "limited", "message": "本站潮汐试用额度已达上限，待管理员调整后恢复。"}
                if daily >= 5:
                    return {"status": "limited", "message": "今日潮汐新查询次数已达上限，已查询的位置仍可查看。"}
                db.execute("INSERT INTO tide_requests VALUES (?, ?)", (user_id, str(today)))
            result = await MarineService._fetch_tide(place, requested_date, days)
            if result.get("status") != "ok":
                result["retry_after"] = time.time() + 300
            with sqlite3.connect(_TIDE_DB, timeout=5) as db:
                db.execute("INSERT OR REPLACE INTO tide_cache VALUES (?, ?)", (key, json.dumps(result)))
            return result

    @staticmethod
    async def _fetch_tide(place: dict[str, Any], requested_date: date_type, days: int) -> dict[str, Any]:
        if not settings.WORLDTIDES_API_KEY:
            return {
                "status": "unconfigured",
                "message": "潮汐服务尚未配置 WorldTides API Key。",
                "source": "WorldTides",
                "source_url": "https://www.worldtides.info/",
            }
        params = {
            "heights": "", "extremes": "", "date": requested_date.isoformat(), "days": days,
            "localtime": "", "lat": place["latitude"], "lon": place["longitude"],
            "key": settings.WORLDTIDES_API_KEY,
        }
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(15, connect=5)) as client:
                response = await client.post(settings.WORLDTIDES_API_URL, data=params)
                response.raise_for_status()
                payload = response.json()
            if not isinstance(payload, dict) or str(payload.get("status")) != "200":
                return {"status": "unavailable", "message": "WorldTides 暂时没有返回潮汐数据。", "source": "WorldTides", "source_url": "https://www.worldtides.info/"}
        except (httpx.HTTPError, ValueError, TypeError):
            return {"status": "unavailable", "message": "潮汐服务暂时无法访问，请稍后重试。", "source": "WorldTides", "source_url": "https://www.worldtides.info/"}

        distance = grid_distance(place['latitude'], place['longitude'], {
            'latitude': payload.get('responseLat'), 'longitude': payload.get('responseLon')})
        if distance is None or distance > 30:
            return {"status": "unavailable", "message": "无法确认附近潮汐预测点，或返回位置距离超过 30 公里。请选择目标海岸区域查询。"}

        def height(item: Any) -> float | None:
            value = item.get("height") if isinstance(item, dict) else None
            if isinstance(value, bool):
                return None
            try:
                value = float(value)
                return value if math.isfinite(value) else None
            except (TypeError, ValueError):
                return None

        heights = []
        for item in (payload.get("heights") if isinstance(payload.get("heights"), list) else []):
            if not isinstance(item, dict) or height(item) is None:
                continue
            stamp = item.get("dt")
            if not isinstance(stamp, bool) and isinstance(stamp, (int, float)) and math.isfinite(stamp) and 0 < stamp < 4102444800:
                heights.append({"time": int(stamp), "height_m": height(item), "local_time": item.get("date")})
        extremes = []
        for item in (payload.get("extremes") if isinstance(payload.get("extremes"), list) else []):
            if not isinstance(item, dict) or height(item) is None:
                continue
            stamp = item.get("dt")
            kind = item.get("type")
            if not isinstance(stamp, bool) and isinstance(stamp, (int, float)) and math.isfinite(stamp) and 0 < stamp < 4102444800 and kind in {"High", "Low", "H", "L"}:
                extremes.append({"time": int(stamp), "height_m": height(item), "type": "high" if kind in {"High", "H"} else "low", "local_time": item.get("date")})
        if not heights and not extremes:
            return {"status": "unavailable", "message": "WorldTides 返回了空潮汐数据。", "source": "WorldTides", "source_url": "https://www.worldtides.info/"}
        return {
            "status": "ok", "source": "WorldTides", "source_url": "https://www.worldtides.info/",
            "retrieved_at": datetime.now(timezone.utc).isoformat(), "timezone": payload.get("timezone"),
            "station": payload.get("station"), "response_point": {"latitude": payload.get("responseLat"), "longitude": payload.get("responseLon")},
            "datum": payload.get("responseDatum"), "atlas": payload.get("atlas"),
            "distance_km": distance,
            "copyright": payload.get("copyright"), "credits_used": payload.get("callCount"),
            "heights": sorted(heights, key=lambda x: x["time"]), "extremes": sorted(extremes, key=lambda x: x["time"]),
        }

    @staticmethod
    async def _cached(key, fetch) -> dict[str, Any]:
        # Fixed lock buckets bound both lock storage and upstream concurrency.
        async with _locks.setdefault(hash(key) % _LOCK_BUCKETS, asyncio.Lock()):
            cached = _cache.get(key)
            ttl = 120 if cached and cached[1]["status"] != "ok" else _CACHE_SECONDS
            if cached and time.monotonic() - cached[0] < ttl:
                _cache.move_to_end(key)
                return cached[1]
            result = await fetch()
            _cache[key] = (time.monotonic(), result)
            _cache.move_to_end(key)
            while len(_cache) > _CACHE_LIMIT:
                _cache.popitem(last=False)
            return result

    @staticmethod
    async def _fetch(region_id: str, days: int) -> dict[str, Any]:
        return await MarineService._fetch_point({'id': region_id, **MARINE_REGIONS[region_id]}, days)

    @staticmethod
    async def _fetch_point(region: dict[str, Any], days: int, check_distance: bool = False) -> dict[str, Any]:
        common = {"latitude": region["latitude"], "longitude": region["longitude"],
                  "forecast_days": days, "timezone": "Asia/Shanghai", "timeformat": "unixtime"}
        marine_fields = ["wave_height", "wave_direction", "wave_period", "wind_wave_height",
                         "swell_wave_height", "swell_wave_direction", "swell_wave_period",
                         "sea_surface_temperature", "ocean_current_velocity", "ocean_current_direction"]
        weather_fields = ["wind_speed_10m", "wind_gusts_10m", "wind_direction_10m",
                          "temperature_2m", "precipitation", "pressure_msl", "visibility"]
        async def request(client, url, fields, extra):
            try:
                response = await client.get(url, params={**common, "hourly": ",".join(fields), **extra})
                response.raise_for_status()
                payload = response.json()
                if not isinstance(payload, dict) or not isinstance(payload.get("hourly_units"), dict):
                    return None
                hourly = payload.get("hourly")
                if not isinstance(hourly, dict) or not isinstance(hourly.get("time"), list) or not hourly["time"]:
                    return None
                return payload
            except (httpx.HTTPError, ValueError, TypeError):
                return None
        async with httpx.AsyncClient(timeout=httpx.Timeout(15, connect=5)) as client:
            marine, weather = await asyncio.gather(
                request(client, settings.MARINE_API_URL, marine_fields, {"cell_selection": "sea"}),
                request(client, settings.OPEN_METEO_API_URL + "/forecast", weather_fields, {"wind_speed_unit": "ms"}),
            )
        distance = grid_distance(region['latitude'], region['longitude'], marine)
        marine_point = {k: marine.get(k) for k in ('latitude', 'longitude')} if marine and distance is not None else None
        coverage = None
        if check_distance and marine:
            # A product cutoff only; proximity does not verify local coastal accuracy.
            if distance is None:
                coverage = 'unknown_grid'
                marine = None
            elif distance > 30:
                coverage = 'grid_too_far'
                marine = None
        rows: dict[int, dict] = {}
        available = []
        for payload, fields in [(marine, marine_fields), (weather, weather_fields)]:
            has_data = False
            if not payload:
                available.append(False)
                continue
            hourly = payload["hourly"]
            for i, stamp in enumerate(hourly["time"]):
                if isinstance(stamp, bool) or not isinstance(stamp, (int, float)) or not math.isfinite(stamp) or not 0 < stamp < 4102444800:
                    continue
                row = rows.setdefault(int(stamp), {"time": int(stamp)})
                for field in fields:
                    values = hourly.get(field, [])
                    value = values[i] if isinstance(values, list) and i < len(values) else None
                    row[field] = normalize_value(value, payload["hourly_units"].get(field), field)
                    has_data = has_data or row[field] is not None
            available.append(has_data)
        def point(payload):
            return {"latitude": payload.get("latitude"), "longitude": payload.get("longitude")} if payload else None
        return {
            "region": region,
            "status": "ok" if all(available) else "partial" if any(available) else "unavailable",
            "source": "Open-Meteo / Météo-France / ECMWF / NOAA / DWD (best match)",
            "source_url": "https://open-meteo.com/en/docs/marine-weather-api",
            "retrieved_at": datetime.now(timezone.utc).isoformat(),
            "timezone": "Asia/Shanghai", "marine_available": available[0], "weather_available": available[1],
            "grid_points": {"marine": marine_point, "weather": point(weather)},
            "marine_grid_distance_km": distance,
            "marine_coverage": coverage or ('available' if available[0] else 'unavailable'),
            "hourly": [rows[t] for t in sorted(rows)] if any(available) else [],
            "units": {**(marine or {}).get("hourly_units", {}), **(weather or {}).get("hourly_units", {}),
                      "ocean_current_velocity": "m/s", "wind_speed_10m": "m/s", "wind_gusts_10m": "m/s"},
            "tide": {"status": "on_demand", "message": "登录后可单独查询 WorldTides 潮汐预报。"},
        }
