from datetime import datetime, timedelta, timezone
from decimal import Decimal
from app.services import fishing_taxonomy as taxonomy
from app.models.taxonomy import IceFishingEvidence
from fastapi import APIRouter, Request, Depends, File, Form, HTTPException, UploadFile, status, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import case, inspect as sa_inspect, select, delete, or_, and_
from app.models.sea import PrivatePosition, PublicPosition, SpotSource, SpotVerification
from sqlalchemy.orm import selectinload, undefer
from app.schemas.sea import Environment
from app.services.spot_location import compact
from typing import List
from app.core.config import get_db, settings
from app.core.spot_water import WATER_TYPE_BY_COASTAL_ENVIRONMENT, spot_water_type
from app.core.deps import can_manage_user_content, get_current_user, is_admin_user, is_root_admin_user, get_optional_user
from app.schemas import FishingSpotResponse, FishingSpotCreate, SpotLocationRequest
from app.repositories import FishingSpotRepository
from app.services import WeatherService
from app.models import CatchLog, FishingSpot, SpotReview
from app.services.spot_catalog import snapshot
from app.services.coordinates import verified
from app.services.public_spots import public_catch_condition, public_conditions, published, public_log, public_spot, safe_location, weather_view, verified_access_condition, display_status_expression, display_status
from app.services import spot_media
from app.services.spot_location import resolve_location, prepare_location

router = APIRouter(prefix="/api/spots", tags=["spots"])
PUBLISHER_DISPLAY_NAME = "管理员发布"
def administrative_name(value):
    return compact(value).removesuffix("市").removesuffix("省")


def public_user_nickname(user) -> str:
    if not user:
        return PUBLISHER_DISPLAY_NAME
    if is_root_admin_user(user):
        return PUBLISHER_DISPLAY_NAME
    return user.nickname


def build_spot_response(spot: FishingSpot) -> dict:
    user = None
    if "user" not in sa_inspect(spot).unloaded:
        user = spot.user
    environment = spot.__dict__.get("water_environment")

    return {
        "id": spot.id,
        "user_id": spot.user_id,
        "name": spot.name,
        "province": spot.province,
        "city": spot.city,
        "latitude": float(spot.latitude) if spot.latitude is not None else None,
        "longitude": float(spot.longitude) if spot.longitude is not None else None,
        "coordinate_crs": spot.coordinate_crs,
        "coordinate_source": spot.coordinate_source,
        "coordinates_verified": verified(spot),
        "location_text": (spot.catalog_data or {}).get("location_input"),
        "location_accuracy": (spot.catalog_data or {}).get("coordinate_accuracy"),
        "water_type": spot_water_type(spot.water_type, environment),
        "water_environment": environment,
        "target_species": spot.target_species,
        "best_season": spot.best_season,
        "image_url": spot.image_url,
        "tags": spot.tags,
        "description": spot.description,
        "created_at": spot.created_at,
        "user_nickname": public_user_nickname(user),
        **{key: getattr(spot, key) for key in ['catalog_key','district','sea_area','coastal_area','parent_id','location_type','fishing_status','publish_status','verification_level','last_verified_at','catalog_data','fishing_status_source']},
        'fishing_status': display_status(spot),
    }



def filter_spots(query, params):
    region = params.get("region")
    province = params.get("province")
    city = params.get("city")
    district = params.get("district")
    location_type = params.get("location_type")
    confirmed_only = params.get("confirmed_only")
    keyword = params.get("keyword")
    water_environment = params.get("water_environment")
    water_type = params.get("water_type")
    tag = params.get("tag")
    if region in {'bohai', 'northern_yellow_sea'}:
        query = query.where(FishingSpot.sea_area == region)
    elif region in {'liaoning', 'hebei', 'tianjin'}:
        query = query.where(FishingSpot.province == {'liaoning':'辽宁省','hebei':'河北省','tianjin':'天津市'}[region])
    for column, value in [(FishingSpot.province, province), (FishingSpot.city, city), (FishingSpot.district, district), (FishingSpot.location_type, location_type)]:
        if value:
            query = query.where(column == value)
    if confirmed_only is True or confirmed_only == 'true':
        query = query.where(verified_access_condition())
    if params.get('fishing_status') in {'confirmed_fishing', 'conditional_fishing', 'prohibited', 'unknown'}:
        query = query.where(display_status_expression() == params['fishing_status'])
    if keyword:
        like = f"%{keyword}%"
        query = query.where(
            (FishingSpot.name.ilike(like))
            | (FishingSpot.city.ilike(like))
            | (FishingSpot.target_species.ilike(like))
            | (FishingSpot.description.ilike(like))
        )
    if water_environment:
        query = query.where(FishingSpot.water_environment == water_environment)
    if water_type:
        effective_type = case(WATER_TYPE_BY_COASTAL_ENVIRONMENT, value=FishingSpot.water_environment, else_=FishingSpot.water_type)
        query = query.where(effective_type == water_type)
    if tag:
        query = query.where(FishingSpot.tags.ilike(f"%{tag}%"))
    return query

@router.get("", response_model=List[FishingSpotResponse])
async def get_all_spots(
    keyword: str | None = None,
    water_type: str | None = None,
    water_environment: Environment | None = None,
    tag: str | None = None,
    region: str | None = None,
    province: str | None = None,
    city: str | None = None,
    district: str | None = None,
    location_type: str | None = None,
    confirmed_only: bool = False,
    fishing_status: str | None = None,
    term: list[str] = Query(default=[]),
    offset: int = Query(0, ge=0), limit: int = Query(100, ge=1, le=100),
    session: AsyncSession = Depends(get_db),
    user=Depends(get_optional_user),
):
    query = (
        select(FishingSpot).where(*public_conditions(include_prohibited=True))
        .options(selectinload(FishingSpot.user), selectinload(FishingSpot.public_position), undefer(FishingSpot.water_environment))
        .order_by((display_status_expression() == "confirmed_fishing").desc(), (display_status_expression() == "conditional_fishing").desc(), FishingSpot.created_at.desc(), FishingSpot.id.desc())
    )
    query=filter_spots(query, locals())
    query = await taxonomy.apply_filters(session, query, "fishing_spots", FishingSpot.id, term)
    result = await session.execute(query.offset(offset).limit(limit))
    spots = result.scalars().all()

    media = await spot_media.allowed_urls(session, (spot.image_url for spot in spots), "spots")
    classifications = await taxonomy.for_owners(session, "fishing_spots", [spot.id for spot in spots])
    return [dict(public_spot(spot, public_user_nickname(spot.user), media),
                 classification=classifications.get(spot.id, []),
                 can_manage=bool(user and can_manage_user_content(user, spot.user_id))) for spot in spots]

@router.get("/mine", response_model=List[FishingSpotResponse])
async def get_my_spots(request: Request, archived: bool = False, offset: int = Query(0, ge=0), limit: int = Query(100, ge=1, le=100), user = Depends(get_current_user), session: AsyncSession = Depends(get_db)):
    query = (
        select(FishingSpot).where(FishingSpot.publish_status == "archived" if archived else FishingSpot.publish_status != "archived")
        .options(selectinload(FishingSpot.user), selectinload(FishingSpot.public_position), undefer(FishingSpot.water_environment))
        .order_by(FishingSpot.created_at.desc())
    )
    query = filter_spots(query.where(FishingSpot.user_id == user.id), request.query_params)
    query = await taxonomy.apply_filters(session, query, "fishing_spots", FishingSpot.id, request.query_params.getlist("term"))
    result = await session.execute(query.offset(offset).limit(limit))
    spots = result.scalars().all()

    classifications = await taxonomy.for_owners(session, "fishing_spots", [spot.id for spot in spots])
    returned_ids = [spot.id for spot in spots if spot.publish_status == 'draft']
    reasons = {}
    if returned_ids:
        reviews = (await session.scalars(select(SpotReview).where(
            SpotReview.spot_id.in_(returned_ids), SpotReview.reviewer_id.is_not(None),
            SpotReview.proposal["publish_status"].as_string() == 'draft').order_by(SpotReview.id.desc()))).all()
        for review in reviews:
            reasons.setdefault(review.spot_id, review.reason)
    return [dict(build_spot_response(spot), classification=classifications.get(spot.id, []),
                 review_return_reason=reasons.get(spot.id), can_manage=True) for spot in spots]


@router.get('/record-options')
async def record_options(q: str = Query('', max_length=100), selected: int | None = None,
                         log_id: int | None = None, history: bool = False,
                         offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=100),
                         user=Depends(get_current_user), session: AsyncSession = Depends(get_db)):
    query = select(FishingSpot).options(undefer(FishingSpot.water_environment))
    allowed = or_(and_(*public_conditions()), and_(FishingSpot.user_id == user.id, FishingSpot.publish_status != 'archived'))
    if history:
        allowed = FishingSpot.id.in_(select(CatchLog.spot_id).where(CatchLog.user_id == user.id))
    if log_id:
        log = await session.get(CatchLog, log_id)
        if not log or not can_manage_user_content(user, log.user_id):
            raise HTTPException(404, '记录不存在')
        allowed = or_(allowed, FishingSpot.id == log.spot_id)
    query = query.where(allowed)
    if selected:
        query = query.where(FishingSpot.id == selected)
    if q:
        query = query.where(or_(FishingSpot.name.contains(q, autoescape=True), FishingSpot.city.contains(q, autoescape=True)))
    rows = (await session.scalars(query.order_by((FishingSpot.user_id == user.id).desc(), FishingSpot.id.desc()).offset(offset).limit(limit))).all()
    return [dict(id=s.id, name=s.name, city=s.city, province=s.province,
                 water_type=spot_water_type(s.water_type, s.water_environment),
                 target_species=s.target_species, publish_status=s.publish_status, own=s.user_id == user.id) for s in rows]

@router.post("/resolve-location")
async def resolve_spot_location(data: SpotLocationRequest, user=Depends(get_current_user)):
    return await resolve_location(data.name, data.province, data.city, data.location_text)

@router.get("/{spot_id}/edit", response_model=FishingSpotResponse)
async def edit_data(spot_id: int, user=Depends(get_current_user), session: AsyncSession = Depends(get_db)):
    spot = await FishingSpotRepository.get_spot_by_id(session, spot_id)
    if not spot or not can_manage_user_content(user, spot.user_id):
        raise HTTPException(404, "地点不存在")
    classification = (await taxonomy.for_owners(session, "fishing_spots", [spot_id])).get(spot_id, [])
    return dict(build_spot_response(spot), classification=classification, can_manage=True)


@router.get("/{spot_id}", response_model=FishingSpotResponse)
async def get_spot(spot_id: int, session: AsyncSession = Depends(get_db), user=Depends(get_optional_user)):
    result = await session.execute(
        select(FishingSpot)
        .where(FishingSpot.id == spot_id)
        .options(selectinload(FishingSpot.user), selectinload(FishingSpot.public_position), undefer(FishingSpot.water_environment))
    )
    spot = result.scalar_one_or_none()
    if not published(spot, include_prohibited=True):
        raise HTTPException(404, "地点未公开")
    media = await spot_media.allowed_urls(session, [spot.image_url], "spots")
    classification = (await taxonomy.for_owners(session, "fishing_spots", [spot_id])).get(spot_id, [])
    evidence = await session.get(IceFishingEvidence, spot_id)
    ice = (dict(status=evidence.status, source_url=evidence.source_url, verified_on=evidence.verified_on)
           if evidence else dict(status="unverified"))
    return dict(public_spot(spot, public_user_nickname(spot.user), media),
                classification=classification, ice_fishing=ice,
                can_manage=bool(user and can_manage_user_content(user, spot.user_id)))

async def _publish_spot_for_admin(session: AsyncSession, spot: FishingSpot, admin, accuracy: str | None = None) -> None:
    now = datetime.now(timezone.utc)
    now_naive = now.replace(tzinfo=None)
    spot.publish_status = "published"
    if verified(spot):
        grant_accuracy = "area_reference" if accuracy == "area_reference" else "point"
        source = SpotSource(
            spot_id=spot.id,
            kind="operator",
            title="管理员定位发布",
            url=f"https://www.anglrlog.com/spots/{spot.id}",
            notes="管理员通过地图搜索、点选或当前位置直接发布",
        )
        session.add(source)
        await session.flush()
        lat = Decimal(f"{float(spot.latitude):.6f}")
        lon = Decimal(f"{float(spot.longitude):.6f}")
        spot.fishing_status = "confirmed_fishing"
        spot.fishing_status_source = f"{source.title} · {source.url}"
        spot.last_verified_at = now_naive
        for subject in ("identity", "access", "position"):
            session.add(SpotVerification(
                spot_id=spot.id,
                source_id=source.id,
                reviewer_id=admin.id,
                subject=subject,
                result="verified",
                notes="管理员定位发布",
                verified_at=now,
            ))
        await session.merge(PrivatePosition(
            spot_id=spot.id,
            source_id=source.id,
            latitude=lat,
            longitude=lon,
            coordinate_crs="WGS84",
        ))
        await session.merge(PublicPosition(
            spot_id=spot.id,
            source_id=source.id,
            reviewer_id=admin.id,
            accuracy=grant_accuracy,
            latitude=lat,
            longitude=lon,
            expires_at=now + timedelta(days=3650),
        ))
    await session.commit()
    await session.refresh(spot)


@router.post("", response_model=FishingSpotResponse)
async def create_spot(spot_data: FishingSpotCreate, user = Depends(get_current_user),
                      session: AsyncSession = Depends(get_db)):
    """创建用户自定义钓点"""
    await spot_media.check_ownership(session, spot_data.image_url, "spots", user.id)
    await prepare_location(spot_data)
    spot = await FishingSpotRepository.create_spot(session, user.id, spot_data)
    if settings.SPOT_QUICK_PUBLISH_ENABLED and spot_data.publish_immediately and is_admin_user(user):
        await _publish_spot_for_admin(session, spot, user, spot_data.location_accuracy)
    spot.user = user
    return dict(build_spot_response(spot), can_manage=True)


@router.post("/image")
async def upload_spot_image(
    image: UploadFile = File(...),
    consent: bool = Form(False),
    session: AsyncSession = Depends(get_db),
    user = Depends(get_current_user),
):
    return await spot_media.upload(session, image, "spots", user.id, consent)


@router.put("/{spot_id}", response_model=FishingSpotResponse)
async def update_spot(spot_id: int, spot_data: FishingSpotCreate, user = Depends(get_current_user), session: AsyncSession = Depends(get_db)):
    """更新用户自定义钓点"""
    result = await session.execute(
        select(FishingSpot)
        .where(FishingSpot.id == spot_id).with_for_update()
        .options(selectinload(FishingSpot.user), selectinload(FishingSpot.public_position), undefer(FishingSpot.water_environment))
    )
    spot = result.scalar_one_or_none()
    if not spot:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Spot not found")
    if not can_manage_user_content(user, spot.user_id):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized to update this spot")

    if spot.catalog_key:
        raise HTTPException(409, "资料库地点请通过地点资料审核页面修订")
    if spot.publish_status == "archived":
        raise HTTPException(409, "地点已归档")
    if not await FishingSpotRepository.can_change_water_type(session, spot, spot_data.water_type):
        raise HTTPException(422, "已进入海钓目录的钓点请选择海水或河口咸淡水")
    await spot_media.check_ownership(session, spot_data.image_url, "spots", spot.user_id)
    await prepare_location(spot_data, spot)
    if spot.publish_status == 'published' and not is_admin_user(user):
        pending = (await session.execute(select(SpotReview.id).where(SpotReview.spot_id == spot.id, SpotReview.user_id == user.id, SpotReview.status == 'pending_review').limit(1))).first()
        if pending:
            raise HTTPException(409, '已有待审核修改，请等待处理')
        session.add(SpotReview(spot_id=spot.id, user_id=user.id, reason='用户修改已发布地点', proposal=spot_data.model_dump(mode='json'), before_snapshot=snapshot(spot)))
        await session.commit()
        return {**build_spot_response(spot), 'review_pending': True}
    await session.execute(delete(PublicPosition).where(PublicPosition.spot_id == spot.id))
    if spot.publish_status == 'draft' and spot.user_id == user.id:
        spot.publish_status = 'pending_review'
    updated_spot = await FishingSpotRepository.update_spot(session, spot, spot_data)
    return build_spot_response(updated_spot)

@router.delete("/{spot_id}")
async def delete_spot(spot_id: int, user = Depends(get_current_user), session: AsyncSession = Depends(get_db)):
    """删除用户自定义钓点"""
    spot = await FishingSpotRepository.get_spot_by_id(session, spot_id, lock=True)
    if not spot:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Spot not found")
    if not can_manage_user_content(user, spot.user_id):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized to delete this spot")

    if spot.catalog_key and not is_admin_user(user):
        raise HTTPException(409, '资料库地点请归档，不能删除历史关联')
    if spot.publish_status != "archived":
        before = snapshot(spot)
        spot.publish_status = "archived"
        await session.execute(delete(PublicPosition).where(PublicPosition.spot_id == spot.id))
        session.add(SpotReview(spot_id=spot.id, user_id=user.id, status="accepted",
                               reason="删除并归档钓点", before_snapshot=before, proposal={"publish_status": "archived"}))
        await session.commit()
    return {"message": "钓点已删除", "archived": True}


@router.post('/{spot_id}/restore')
async def restore_spot(spot_id:int,user=Depends(get_current_user),session:AsyncSession=Depends(get_db)):
    spot=await FishingSpotRepository.get_spot_by_id(session,spot_id,lock=True)
    if not spot or not can_manage_user_content(user,spot.user_id): raise HTTPException(404,'地点不存在')
    if spot.catalog_key: raise HTTPException(409,'资料库地点请交管理员重新核验')
    if spot.publish_status=='archived':
        before=snapshot(spot);spot.publish_status='pending_review'
        await session.execute(delete(PublicPosition).where(PublicPosition.spot_id==spot_id))
        session.add(SpotReview(spot_id=spot_id,user_id=user.id,status='accepted',reason='恢复本人钓点，重新审核公开权限',before_snapshot=before,proposal={'publish_status':'pending_review'}))
        await session.commit()
    return {'message':'已恢复为本人钓点，公开展示须重新审核'}

@router.get("/{spot_id}/weather")
async def get_spot_weather(spot_id: int, session: AsyncSession = Depends(get_db), user=Depends(get_optional_user)):
    spot = await session.get(FishingSpot, spot_id, options=[selectinload(FishingSpot.public_position)])
    private = bool(spot and user and can_manage_user_content(user, spot.user_id))
    if not published(spot) and not private:
        raise HTTPException(404, "地点未公开")
    permit = safe_location(spot)
    if private and verified(spot):
        latitude, longitude, accuracy = spot.latitude, spot.longitude, "point"
    elif permit:
        latitude, longitude, accuracy = permit.latitude, permit.longitude, permit.accuracy
    else:
        from app.services.tianditu import TiandituProvider
        area = await TiandituProvider.administrative(spot.city) if spot.city else {}
        matches = [r for r in area.get("results", []) if r.get("place_type") == "administrative"
                   and administrative_name(r.get("name")) == administrative_name(spot.city)
                   and (not r.get("province") or administrative_name(r["province"]) == administrative_name(spot.province))]
        if len(matches) != 1:
            return {"status": "unavailable", "error_code": "region_unavailable", "message": "请选择地区天气参考"}
        latitude, longitude, accuracy = matches[0]["latitude"], matches[0]["longitude"], "administrative"
    data = await WeatherService.get_current_weather(float(latitude), float(longitude), precise=accuracy == "point")
    result = weather_view(data)
    result["location"] = {"id": spot.id, "name": spot.name, "coordinate_accuracy": accuracy}
    return result


@router.get("/{spot_id}/catch-logs")
async def get_spot_logs(spot_id: int, offset: int = Query(0, ge=0), limit: int = Query(30, ge=1, le=100), session: AsyncSession = Depends(get_db), user=Depends(get_optional_user)):
    """获取该钓点的所有记录（所有人都可以看）"""
    spot = await FishingSpotRepository.get_spot_by_id(session, spot_id)
    if not published(spot):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Spot not found")

    # 获取该钓点的所有记录，按时间倒序排列
    result = await session.execute(
        select(CatchLog)
        .where(CatchLog.spot_id == spot_id, public_catch_condition())
        .options(selectinload(CatchLog.user))
        .order_by(CatchLog.fishing_at.desc()).offset(offset).limit(limit)
    )
    logs = result.scalars().all()

    media = await spot_media.allowed_urls(session, (log.photo_urls for log in logs), "logs")
    return [public_log(log, public_user_nickname(log.user), media) for log in logs]
