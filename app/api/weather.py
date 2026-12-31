from __future__ import annotations

from datetime import date as date_type

from fastapi import APIRouter, Query, HTTPException, Depends, Response
from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload, undefer

from app.core.config import get_db
from app.core.deps import get_current_user, get_optional_user
from app.models import FishingSpot
from app.models.sea import SeaArea, SeaRegion, SeaSpotProfile
from app.services.coordinates import verified as coordinates_verified
from app.services.public_spots import public_conditions, public_spot, weather_view
from app.services.weather_service import WeatherService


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


@router.get("/marine/spots")
async def marine_spots(
    response: Response,
    user=Depends(get_optional_user),
    session: AsyncSession = Depends(get_db),
):
    """Return coastal/sea fishing spots synchronized with the public spot & sea directories."""
    from app.api.spots import build_spot_response, public_user_nickname
    from app.services.marine_service import MarineService

    response.headers["Cache-Control"] = "private, no-store"
    response.headers.append("Vary", "Authorization")

    coastal = or_(
        FishingSpot.water_type.in_(("sea", "brackish")),
        FishingSpot.water_environment.in_(("saltwater", "brackish")),
        FishingSpot.sea_area.is_not(None),
        FishingSpot.location_type.is_not(None),
        SeaSpotProfile.spot_id.is_not(None),
    )
    visibility = and_(*public_conditions(include_prohibited=True))
    if user is not None:
        visibility = or_(
            visibility,
            and_(FishingSpot.user_id == user.id, FishingSpot.publish_status != "archived"),
        )

    query = (
        select(FishingSpot, SeaSpotProfile.role, SeaArea.name, SeaRegion.name)
        .outerjoin(SeaSpotProfile, SeaSpotProfile.spot_id == FishingSpot.id)
        .outerjoin(SeaArea, SeaSpotProfile.area_id == SeaArea.id)
        .outerjoin(SeaRegion, SeaSpotProfile.region_id == SeaRegion.id)
        .where(coastal, visibility)
        .options(
            selectinload(FishingSpot.user),
            selectinload(FishingSpot.public_position),
            undefer(FishingSpot.water_environment),
        )
        .order_by(FishingSpot.created_at.desc(), FishingSpot.id.desc())
        .limit(500)
    )
    rows = (await session.execute(query)).all()
    items = []
    for spot, sea_role, area_name, region_name in rows:
        is_own_private = bool(user is not None and spot.user_id == user.id and spot.publish_status != "published")
        if is_own_private:
            item = build_spot_response(spot)
            item["coordinates_verified"] = coordinates_verified(spot)
            item["is_own"] = True
        else:
            item = public_spot(spot, public_user_nickname(spot.user))
            item["is_own"] = bool(user is not None and spot.user_id == user.id)
        fallback = MarineService.match_region(
            province=spot.province,
            city=spot.city,
            district=spot.district,
            name=spot.name,
            coastal_area=spot.coastal_area,
            sea_area=spot.sea_area,
        )
        item.update(
            area_name=area_name,
            region_name=region_name,
            sea_role=sea_role,
            has_sea_profile=sea_role is not None,
            fallback_region_id=fallback["id"] if fallback else None,
            fallback_region_name=fallback["name"] if fallback else None,
            fallback_sea_area=fallback["sea_area"] if fallback else None,
        )
        items.append(item)
    return {"spots": items}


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
