from __future__ import annotations

from datetime import date as date_type

from fastapi import APIRouter, Query, HTTPException, Depends, Response

from app.services.weather_service import WeatherService
from app.services.public_spots import weather_view
from app.core.deps import get_current_user


router = APIRouter(prefix="/api/weather", tags=["weather"])


@router.get("/current")
async def get_current_weather(
    latitude: float = Query(ge=-90, le=90, allow_inf_nan=False),
    longitude: float = Query(ge=-180, le=180, allow_inf_nan=False),
    precise: bool = False,
    home_assistant: bool = False,
):
    if home_assistant:
        weather = await WeatherService.get_current_weather(latitude, longitude, precise=precise, home_assistant=True)
        result = weather_view(weather)
        if "assistant" in weather:
            result["assistant"] = weather["assistant"]
        return result
    weather = await WeatherService.get_current_weather(latitude, longitude, precise=precise)
    # Keep all legacy scalar fields while returning forecast/time/source metadata.
    return weather_view(weather)


@router.get("/geocode")
async def search_locations(
    keyword: str = Query(min_length=1, max_length=120),
    city: str | None = Query(default=None, max_length=50),
):
    return await WeatherService.search_locations(keyword, city=city)


@router.get("/marine/regions")
async def marine_regions():
    from app.services.marine_service import MarineService
    return {"regions": MarineService.regions()}


@router.get("/marine/forecast")
async def marine_forecast(region: str = Query(default="qinhuangdao", max_length=40), days: int = Query(default=3, ge=1, le=3)):
    from app.services.marine_service import MarineService
    try:
        return await MarineService.forecast(region, days)
    except ValueError:
        raise HTTPException(status_code=404, detail="Marine region not found")


@router.get("/marine/position")
async def marine_forecast_at_position(
    latitude: float = Query(ge=-90, le=90, allow_inf_nan=False),
    longitude: float = Query(ge=-180, le=180, allow_inf_nan=False),
    days: int = Query(default=3, ge=1, le=3),
):
    from app.services.marine_service import MarineService
    return await MarineService.forecast_at(latitude, longitude, days)


@router.get("/tide")
async def tide_forecast(
    response: Response,
    user=Depends(get_current_user),
    region: str | None = Query(default=None, max_length=40),
    latitude: float | None = Query(default=None, ge=-90, le=90, allow_inf_nan=False),
    longitude: float | None = Query(default=None, ge=-180, le=180, allow_inf_nan=False),
    date: date_type | None = Query(default=None),
    days: int = Query(default=3, ge=1, le=7),
):
    response.headers["Cache-Control"] = "private, no-store"
    from app.services.marine_service import MarineService
    if region is None and (latitude is None or longitude is None):
        raise HTTPException(status_code=422, detail="region or coordinates required")
    if region is not None and (latitude is not None or longitude is not None):
        raise HTTPException(status_code=422, detail="choose region or coordinates")
    try:
        if region is not None:
            place = MarineService.region(region)
        else:
            place = {"id": "current_position", "name": "当前位置附近", "latitude": latitude, "longitude": longitude}
        return await MarineService.tide(place, user_id=user.id, date=date, days=days)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))

@router.get('/geocode/address')
async def geocode_address(address: str = Query(min_length=1,max_length=120)):
    from app.services.tianditu import TiandituProvider
    return await TiandituProvider.geocode(address)

@router.get('/geocode/reverse')
async def reverse_location(latitude: float = Query(ge=-90,le=90,allow_inf_nan=False),longitude: float = Query(ge=-180,le=180,allow_inf_nan=False)):
    from app.services.tianditu import TiandituProvider
    return await TiandituProvider.reverse(latitude,longitude)

@router.get('/geocode/administrative')
async def administrative_location(keyword: str = Query(min_length=1,max_length=100)):
    from app.services.tianditu import TiandituProvider
    return await TiandituProvider.administrative(keyword)

@router.get('/map-config')
async def map_config():
    from app.core.config import settings
    # Browser key is public by design. Server key must never appear here.
    ready=bool(settings.TIANDITU_BROWSER_KEY)
    return {'status':'ok' if ready else 'not_configured','browser_key':settings.TIANDITU_BROWSER_KEY if ready else '',
            'review_number':settings.TIANDITU_MAP_REVIEW_NUMBER,'message':'' if ready else '地图配置未完成，暂无法加载底图；仍可浏览钓点列表'}
