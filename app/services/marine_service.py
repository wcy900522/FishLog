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
    # 渤海 · 河北 / 天津 / 辽宁 / 山东
    "qinhuangdao": {"name": "秦皇岛", "province": "河北", "city": "秦皇岛", "sea": "渤海", "sea_area": "bohai", "latitude": 39.86, "longitude": 119.57, "featured": True},
    "changli": {"name": "秦皇岛·昌黎", "province": "河北", "city": "秦皇岛", "sea": "渤海", "sea_area": "bohai", "latitude": 39.55, "longitude": 119.32, "keywords": ["昌黎", "北戴河新区", "黄金海岸"]},
    "leting": {"name": "唐山·乐亭", "province": "河北", "city": "唐山", "sea": "渤海", "sea_area": "bohai", "latitude": 39.18, "longitude": 119.12, "keywords": ["乐亭", "月岛", "菩提岛", "祥云岛", "三贝明珠"]},
    "caofeidian": {"name": "曹妃甸", "province": "河北", "city": "唐山", "sea": "渤海", "sea_area": "bohai", "latitude": 39.16, "longitude": 118.95, "featured": True, "keywords": ["曹妃甸", "唐山"]},
    "huanghua": {"name": "黄骅沿海", "province": "河北", "city": "沧州", "sea": "渤海", "sea_area": "bohai", "latitude": 38.32, "longitude": 117.65, "keywords": ["黄骅", "沧州"]},
    "tianjin_binhai": {"name": "天津·滨海/东疆港", "province": "天津", "city": "天津", "sea": "渤海", "sea_area": "bohai", "latitude": 38.98, "longitude": 117.88, "featured": True, "keywords": ["天津", "滨海", "东疆", "大神堂", "北塘", "蔡家堡", "东沽"]},
    "suizhong": {"name": "葫芦岛·绥中", "province": "辽宁", "city": "葫芦岛", "sea": "渤海", "sea_area": "bohai", "latitude": 40.02, "longitude": 119.95, "keywords": ["绥中", "止锚湾"]},
    "huludao": {"name": "葫芦岛", "province": "辽宁", "city": "葫芦岛", "sea": "渤海", "sea_area": "bohai", "latitude": 40.73, "longitude": 120.98, "keywords": ["葫芦岛", "兴城", "觉华岛", "菊花岛"]},
    "jinzhou": {"name": "锦州湾", "province": "辽宁", "city": "锦州", "sea": "渤海", "sea_area": "bohai", "latitude": 40.78, "longitude": 121.10, "keywords": ["锦州"]},
    "panjin": {"name": "辽东湾", "province": "辽宁", "city": "盘锦", "sea": "渤海", "sea_area": "bohai", "latitude": 40.72, "longitude": 121.90, "keywords": ["盘锦", "盘山", "辽东湾"]},
    "yingkou": {"name": "营口·鲅鱼圈", "province": "辽宁", "city": "营口", "sea": "渤海", "sea_area": "bohai", "latitude": 40.27, "longitude": 122.18, "keywords": ["营口", "鲅鱼圈"]},
    "dongying": {"name": "东营·黄河口", "province": "山东", "city": "东营", "sea": "渤海", "sea_area": "bohai", "latitude": 37.75, "longitude": 119.22, "keywords": ["东营", "黄河口", "滨州", "潍坊"]},
    # 黄海北部 · 辽宁
    "dalian": {"name": "大连·旅顺/市区", "province": "辽宁", "city": "大连", "sea": "黄海北部", "sea_area": "northern_yellow_sea", "latitude": 38.85, "longitude": 121.55, "featured": True, "keywords": ["大连", "旅顺", "金普", "普兰店", "瓦房店"]},
    "dalian_changhai": {"name": "大连·长海群岛", "province": "辽宁", "city": "大连", "sea": "黄海北部", "sea_area": "northern_yellow_sea", "latitude": 39.27, "longitude": 122.59, "keywords": ["长海", "大长山", "小长山", "广鹿", "獐子岛", "海洋岛", "哈仙", "格仙", "塞里", "瓜皮", "褡裢"]},
    "dalian_zhuanghe": {"name": "大连·庄河沿海", "province": "辽宁", "city": "大连", "sea": "黄海北部", "sea_area": "northern_yellow_sea", "latitude": 39.65, "longitude": 123.02, "keywords": ["庄河", "石城岛", "王家岛"]},
    "dandong": {"name": "丹东·大鹿岛", "province": "辽宁", "city": "丹东", "sea": "黄海北部", "sea_area": "northern_yellow_sea", "latitude": 39.75, "longitude": 123.75, "keywords": ["丹东", "东港", "大鹿岛"]},
    # 黄海 · 山东 / 江苏
    "yantai": {"name": "烟台·长岛", "province": "山东", "city": "烟台", "sea": "黄海", "sea_area": "yellow_sea", "latitude": 37.65, "longitude": 121.38, "keywords": ["烟台", "长岛", "蓬莱", "芝罘", "莱州"]},
    "weihai": {"name": "威海·荣成", "province": "山东", "city": "威海", "sea": "黄海", "sea_area": "yellow_sea", "latitude": 37.45, "longitude": 122.45, "keywords": ["威海", "荣成", "乳山", "文登"]},
    "qingdao": {"name": "青岛·胶州湾", "province": "山东", "city": "青岛", "sea": "黄海", "sea_area": "yellow_sea", "latitude": 36.02, "longitude": 120.38, "featured": True, "keywords": ["青岛", "栈桥", "胶州湾", "崂山", "黄岛", "即墨"]},
    "rizhao": {"name": "日照沿海", "province": "山东", "city": "日照", "sea": "黄海", "sea_area": "yellow_sea", "latitude": 35.35, "longitude": 119.62, "keywords": ["日照"]},
    "lianyungang": {"name": "连云港·连岛", "province": "江苏", "city": "连云港", "sea": "黄海", "sea_area": "yellow_sea", "latitude": 34.78, "longitude": 119.52, "keywords": ["连云港", "连岛", "盐城"]},
    "nantong": {"name": "南通·启东", "province": "江苏", "city": "南通", "sea": "黄海", "sea_area": "yellow_sea", "latitude": 31.82, "longitude": 121.95, "keywords": ["南通", "启东", "如东"]},
    # 东海 · 上海 / 浙江 / 福建
    "shanghai": {"name": "上海·东海近岸", "province": "上海", "city": "上海", "sea": "东海", "sea_area": "east_china_sea", "latitude": 30.85, "longitude": 122.00, "keywords": ["上海", "崇明", "南汇", "金山", "滴水湖"]},
    "zhoushan": {"name": "舟山群岛", "province": "浙江", "city": "舟山", "sea": "东海", "sea_area": "east_china_sea", "latitude": 29.95, "longitude": 122.35, "featured": True, "keywords": ["舟山", "东极", "嵊泗", "岱山", "普陀", "枸杞"]},
    "ningbo": {"name": "宁波·象山港", "province": "浙江", "city": "宁波", "sea": "东海", "sea_area": "east_china_sea", "latitude": 29.45, "longitude": 122.05, "keywords": ["宁波", "象山", "宁海", "北仑"]},
    "taizhou": {"name": "台州·大陈岛", "province": "浙江", "city": "台州", "sea": "东海", "sea_area": "east_china_sea", "latitude": 28.48, "longitude": 121.90, "keywords": ["台州", "大陈", "温岭", "玉环", "三门"]},
    "wenzhou": {"name": "温州·洞头", "province": "浙江", "city": "温州", "sea": "东海", "sea_area": "east_china_sea", "latitude": 27.82, "longitude": 121.22, "keywords": ["温州", "洞头", "南麂", "苍南", "乐清"]},
    "ningde": {"name": "宁德·霞浦", "province": "福建", "city": "宁德", "sea": "东海", "sea_area": "east_china_sea", "latitude": 26.62, "longitude": 120.15, "keywords": ["宁德", "霞浦", "三都澳", "福鼎"]},
    "fuzhou": {"name": "福州·平潭", "province": "福建", "city": "福州", "sea": "东海", "sea_area": "east_china_sea", "latitude": 25.55, "longitude": 119.85, "keywords": ["福州", "平潭", "连江", "闽江口", "长乐"]},
    "quanzhou": {"name": "泉州湾", "province": "福建", "city": "泉州", "sea": "东海", "sea_area": "east_china_sea", "latitude": 24.80, "longitude": 118.80, "keywords": ["泉州", "莆田", "惠安", "石狮"]},
    "xiamen": {"name": "厦门·五缘湾", "province": "福建", "city": "厦门", "sea": "东海", "sea_area": "east_china_sea", "latitude": 24.48, "longitude": 118.22, "featured": True, "keywords": ["厦门", "五缘湾", "鼓浪屿", "同安"]},
    "zhangzhou": {"name": "漳州·东山岛", "province": "福建", "city": "漳州", "sea": "南海", "sea_area": "south_china_sea", "latitude": 23.70, "longitude": 117.55, "keywords": ["漳州", "东山"]},
    # 南海 · 广东 / 广西 / 海南
    "shantou": {"name": "汕头·南澳岛", "province": "广东", "city": "汕头", "sea": "南海", "sea_area": "south_china_sea", "latitude": 23.40, "longitude": 117.08, "keywords": ["汕头", "南澳", "潮州"]},
    "shanwei": {"name": "汕尾·红海湾", "province": "广东", "city": "汕尾", "sea": "南海", "sea_area": "south_china_sea", "latitude": 22.65, "longitude": 115.55, "keywords": ["汕尾", "红海湾", "陆丰"]},
    "huizhou": {"name": "惠州·大亚湾", "province": "广东", "city": "惠州", "sea": "南海", "sea_area": "south_china_sea", "latitude": 22.58, "longitude": 114.68, "keywords": ["惠州", "大亚湾", "惠东", "巽寮"]},
    "shenzhen": {"name": "深圳·大梅沙/大鹏", "province": "广东", "city": "深圳", "sea": "南海", "sea_area": "south_china_sea", "latitude": 22.52, "longitude": 114.42, "featured": True, "keywords": ["深圳", "大梅沙", "小梅沙", "大鹏", "南澳", "盐田", "蛇口"]},
    "zhuhai": {"name": "珠海·万山群岛", "province": "广东", "city": "珠海", "sea": "南海", "sea_area": "south_china_sea", "latitude": 22.05, "longitude": 113.85, "keywords": ["珠海", "万山", "东澳", "桂山", "外伶仃", "广州", "东莞", "中山", "江门"]},
    "yangjiang": {"name": "阳江·海陵岛", "province": "广东", "city": "阳江", "sea": "南海", "sea_area": "south_china_sea", "latitude": 21.55, "longitude": 111.88, "keywords": ["阳江", "海陵", "茂名"]},
    "zhanjiang": {"name": "湛江·硇洲岛", "province": "广东", "city": "湛江", "sea": "南海", "sea_area": "south_china_sea", "latitude": 20.90, "longitude": 110.65, "keywords": ["湛江", "硇洲", "徐闻"]},
    "beihai": {"name": "北海·涠洲岛", "province": "广西", "city": "北海", "sea": "南海", "sea_area": "south_china_sea", "latitude": 21.05, "longitude": 109.12, "keywords": ["北海", "涠洲", "钦州"]},
    "fangchenggang": {"name": "防城港沿海", "province": "广西", "city": "防城港", "sea": "南海", "sea_area": "south_china_sea", "latitude": 21.48, "longitude": 108.35, "keywords": ["防城港", "东兴"]},
    "haikou": {"name": "海口·琼州海峡", "province": "海南", "city": "海口", "sea": "南海", "sea_area": "south_china_sea", "latitude": 20.12, "longitude": 110.32, "keywords": ["海口", "澄迈", "临高", "儋州"]},
    "wenchang": {"name": "文昌·清澜港", "province": "海南", "city": "文昌", "sea": "南海", "sea_area": "south_china_sea", "latitude": 19.52, "longitude": 110.92, "keywords": ["文昌", "清澜", "琼海", "博鳌"]},
    "wanning": {"name": "万宁·神州半岛", "province": "海南", "city": "万宁", "sea": "南海", "sea_area": "south_china_sea", "latitude": 18.65, "longitude": 110.42, "keywords": ["万宁", "神州", "陵水", "分界洲"]},
    "sanya": {"name": "三亚·亚龙湾", "province": "海南", "city": "三亚", "sea": "南海", "sea_area": "south_china_sea", "latitude": 18.18, "longitude": 109.52, "featured": True, "keywords": ["三亚", "亚龙湾", "西岛", "蜈支洲", "崖州", "乐东", "东方"]},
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


def _public_region(region_id: str, value: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": region_id,
        "name": value["name"],
        "province": value["province"],
        "city": value.get("city", ""),
        "sea": value["sea"],
        "sea_area": value.get("sea_area", ""),
        "latitude": value["latitude"],
        "longitude": value["longitude"],
        "featured": bool(value.get("featured", False)),
    }


def _clean_place(value: str | None) -> str:
    text = (value or "").strip()
    for suffix in ("壮族自治区", "自治区", "特别行政区", "省", "市", "区", "县"):
        if text.endswith(suffix) and len(text) > len(suffix):
            text = text[: -len(suffix)]
    return text


class MarineService:
    @staticmethod
    def region(region_id: str) -> dict[str, Any]:
        if region_id not in MARINE_REGIONS:
            raise ValueError("Marine region not found")
        return _public_region(region_id, MARINE_REGIONS[region_id])

    @staticmethod
    def regions() -> list[dict[str, Any]]:
        return [_public_region(key, value) for key, value in MARINE_REGIONS.items()]

    @staticmethod
    def match_region(
        *,
        province: str | None = None,
        city: str | None = None,
        district: str | None = None,
        name: str | None = None,
        coastal_area: str | None = None,
        sea_area: str | None = None,
    ) -> dict[str, Any] | None:
        """Find the closest public coastal reference region for a spot without leaking coordinates."""
        prov = _clean_place(province)
        city_clean = _clean_place(city)
        detail_text = " ".join(part.strip() for part in (district, coastal_area, name, city) if part and part.strip())

        # 1. Specific keyword / district / spot-name match (respecting province when supplied)
        best_kw: tuple[int, str] | None = None
        for region_id, meta in MARINE_REGIONS.items():
            if prov and meta["province"] != prov:
                continue
            for kw in meta.get("keywords", ()):
                if kw and kw in detail_text:
                    score = len(kw) + (2 if district and kw in district else 0)
                    if best_kw is None or score > best_kw[0]:
                        best_kw = (score, region_id)
        if best_kw is not None:
            return _public_region(best_kw[1], MARINE_REGIONS[best_kw[1]])

        # 2. Direct city match
        if city_clean:
            for region_id, meta in MARINE_REGIONS.items():
                if prov and meta["province"] != prov:
                    continue
                if meta.get("city") == city_clean:
                    return _public_region(region_id, meta)

        # 3. Province match
        if prov:
            for region_id, meta in MARINE_REGIONS.items():
                if meta["province"] == prov:
                    return _public_region(region_id, meta)

        # 4. Sea area fallback
        if sea_area:
            for region_id, meta in MARINE_REGIONS.items():
                if meta.get("sea_area") == sea_area:
                    return _public_region(region_id, meta)
        return None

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
        return await MarineService._fetch_point(_public_region(region_id, MARINE_REGIONS[region_id]), days)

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
