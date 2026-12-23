"""Authenticated Phase 1 API. Public discovery is enabled in a later release."""
from datetime import datetime, timezone
import unicodedata
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select, delete, update, func
from sqlalchemy.orm import undefer, selectinload
from sqlalchemy.exc import IntegrityError
from sqlalchemy.dialects.postgresql import insert
from app.models import FishSpecies
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.config import get_db, settings
from app.core.deps import require_admin_user
from app.models import CatchLog, FishingSpot, sea as db
from app.api.spots import public_user_nickname
from app.services.public_spots import public_catch_condition, public_conditions, public_log, public_spot
from app.services import sea_catches
from app.services import sea_discovery as discovery, sea_fleet as fleet
from app.services.spot_media import allowed_urls
from app.schemas import sea as schema


def enabled():
    if not settings.SEA_ADMIN_ENABLED:
        raise HTTPException(404, "海钓管理尚未开放")


router = APIRouter(prefix="/api/admin/sea", tags=["sea-resources"],
                   dependencies=[Depends(require_admin_user), Depends(enabled)])


def fields(row):
    return {col.key: getattr(row, col.key) for col in row.__table__.columns}


async def flush(session):
    try:
        await session.flush()
    except IntegrityError:
        await session.rollback()
        raise HTTPException(409, "标识重复、引用不存在或资料约束冲突") from None


async def add(session, model, values):
    row = model(**values)
    session.add(row)
    await flush(session)
    return row


async def attach(session, model, owner_key, owner_id, field, values):
    for value in sorted(set(values)):
        session.add(model(**{owner_key: owner_id, field: value}))
    await flush(session)


def register_directory(path, model, payload_type):
    async def create(payload: payload_type, session: AsyncSession = Depends(get_db)):
        row = await add(session, model, payload.model_dump())
        await session.commit()
        return fields(row)

    router.add_api_route("/" + path, create, methods=["POST"], name="create_sea_" + path)


def register_reads(path, model):
    async def index(offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=100),
                    session: AsyncSession = Depends(get_db)):
        query = select(model).order_by(model.id).offset(offset).limit(limit)
        return [fields(row) for row in (await session.scalars(query)).all()]

    async def detail(resource_id: int, session: AsyncSession = Depends(get_db)):
        row = await session.get(model, resource_id)
        if row is None:
            raise HTTPException(404, "资源不存在")
        return fields(row)

    router.add_api_route("/" + path, index, methods=["GET"], name="list_sea_" + path)
    router.add_api_route("/" + path + "/{resource_id}", detail, methods=["GET"], name="get_sea_" + path)


for path, model, payload in [("areas", db.SeaArea, schema.Area), ("operators", db.BoatOperator, schema.Operator),
                              ("boats", db.FishingBoat, schema.Boat)]:
    register_directory(path, model, payload)
for path, model in [("areas", db.SeaArea), ("operators", db.BoatOperator), ("boats", db.FishingBoat),
                    ("sources", db.SpotSource), ("verifications", db.SpotVerification),
                    ("observations", db.SalinityObservation)]:
    register_reads(path, model)


@router.post("/regions")
async def create_region(payload: schema.Region, session: AsyncSession = Depends(get_db)):
    row = await add(session, db.SeaRegion, payload.model_dump(exclude={"area_ids"}))
    await attach(session, db.AreaRegion, "region_id", row.id, "area_id", payload.area_ids)
    await session.commit()
    return {**fields(row), "area_ids": sorted(set(payload.area_ids))}


register_reads("regions", db.SeaRegion)


@router.post("/services")
async def create_service(payload: schema.Service, session: AsyncSession = Depends(get_db)):
    return await write_service(payload, session)


@router.put("/services/{service_id}")
async def edit_service(service_id: int, payload: schema.Service, session: AsyncSession = Depends(get_db)):
    return await write_service(payload, session, service_id)


async def write_service(payload, session, service_id=None):
    boat = await session.get(db.FishingBoat, payload.boat_id, with_for_update=True)
    if not boat:
        raise HTTPException(422, "船舶不存在")
    operator = await session.get(db.BoatOperator, boat.operator_id)
    if payload.active and (operator.operating_status == "closed" or not boat.active or payload.passengers is None or boat.passenger_capacity is None):
        raise HTTPException(422, "启用服务需要在役船舶和已知核载、出海人数")
    if payload.passengers and boat.passenger_capacity is not None and payload.passengers > boat.passenger_capacity:
        raise HTTPException(422, "出海人数超过船舶核载")
    ids = sorted(set(payload.spot_ids))
    if ids:
        available = await session.scalars(select(FishingSpot).where(FishingSpot.id.in_(ids))
                                          .order_by(FishingSpot.id).with_for_update())
        spots = available.all()
        if len(spots) != len(ids) or any(s.publish_status == "archived" for s in spots):
            raise HTTPException(409, "关联地点不存在或已归档")
    values = payload.model_dump(exclude={"spot_ids"})
    if service_id is None:
        row = await add(session, db.CharterService, values)
    else:
        row = await locked(session, db.CharterService, service_id)
        if row.boat_id != boat.id:
            raise HTTPException(409, "变更服务船舶需要重新建档")
        for key, value in values.items():
            setattr(row, key, value)
        await fleet.invalidate(session,"services",row.id)
        await session.execute(delete(db.SpotServiceRelation).filter_by(service_id=service_id))
    await attach(session, db.SpotServiceRelation, "service_id", row.id, "spot_id", ids)
    await session.commit()
    return {**fields(row), "spot_ids": ids}


@router.get("/services/{service_id}")
async def service_detail(service_id: int, session: AsyncSession = Depends(get_db)):
    row = await session.get(db.CharterService, service_id)
    if not row:
        raise HTTPException(404, "服务不存在")
    spots = await session.scalars(select(db.SpotServiceRelation.spot_id)
                                   .where(db.SpotServiceRelation.service_id == service_id)
                                   .order_by(db.SpotServiceRelation.spot_id))
    return {**fields(row), "spot_ids": spots.all()}


@router.get("/services")
async def services(offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=100),
                   session: AsyncSession = Depends(get_db)):
    result = await session.scalars(select(db.CharterService).order_by(db.CharterService.id).offset(offset).limit(limit))
    return [fields(row) for row in result]


ASSOCIATIONS = {"types": (db.SpotType, "kind"), "methods": (db.SpotMethod, "method"),
                "months": (db.SpotMonth, "month"), "species_ids": (db.SpotSpecies, "species_id")}


async def save_profile(session, spot, payload):
    if payload.island_id:
        island = await session.get(db.SeaRegion, payload.island_id)
        if not island or island.kind != "island":
            raise HTTPException(422, "所属岛屿须为已登记的海岛")
    spot.water_environment = payload.water_environment
    values = payload.model_dump(exclude=set(ASSOCIATIONS) | {"water_environment"})
    row = await add(session, db.SeaSpotProfile, {"spot_id": spot.id, **values})
    for key, (model, field) in ASSOCIATIONS.items():
        await attach(session, model, "spot_id", spot.id, field, getattr(payload, key))
    await session.commit()
    return {**fields(row), "water_environment": spot.water_environment,
            **{key: sorted(set(getattr(payload, key))) for key in ASSOCIATIONS}}


@router.post("/spots")
async def create_candidate(payload: schema.Candidate, session: AsyncSession = Depends(get_db)):
    spot = await add(session, FishingSpot, {**payload.model_dump(exclude={"profile"}), "publish_status": "pending_review",
                                            "water_type": "sea" if payload.profile.water_environment == "saltwater" else "other"})
    return await save_profile(session, spot, payload.profile)


@router.post("/spots/{spot_id}/profile")
async def create_profile(spot_id: int, payload: schema.Profile, session: AsyncSession = Depends(get_db)):
    spot = await session.get(FishingSpot, spot_id, with_for_update=True)
    if not spot:
        raise HTTPException(404, "地点不存在")
    if spot.publish_status == "archived":
        raise HTTPException(409, "地点已归档")
    return await save_profile(session, spot, payload)


@router.get("/spots/{spot_id}/profile")
async def profile(spot_id: int, session: AsyncSession = Depends(get_db)):
    row = await session.get(db.SeaSpotProfile, spot_id)
    if not row:
        raise HTTPException(404, "档案不存在")
    result = fields(row)
    result["water_environment"] = await session.scalar(select(FishingSpot.water_environment).where(FishingSpot.id == spot_id))
    for key, (model, field) in ASSOCIATIONS.items():
        column = getattr(model, field)
        result[key] = (await session.scalars(select(column).where(model.spot_id == spot_id).order_by(column))).all()
    return result


@router.post("/spots/{spot_id}/sources")
async def add_source(spot_id: int, payload: schema.Source, session: AsyncSession = Depends(get_db)):
    spot = await locked(session, FishingSpot, spot_id)
    if spot.publish_status == "archived":
        raise HTTPException(409, "地点已归档")
    row = await add(session, db.SpotSource, {**payload.model_dump(), "url": str(payload.url), "spot_id": spot_id})
    await session.commit()
    return fields(row)


async def matching_source(session, spot_id, source_id):
    row = await session.get(db.SpotSource, source_id)
    if not row or row.spot_id != spot_id:
        raise HTTPException(422, "来源与地点不匹配")
    return row


@router.post("/spots/{spot_id}/verifications")
async def verify(spot_id: int, payload: schema.Verification, admin=Depends(require_admin_user),
                 session: AsyncSession = Depends(get_db)):
    target = await session.get(FishingSpot, spot_id, with_for_update=True)
    if not target or target.publish_status == "archived":
        raise HTTPException(409,"地点不存在或已归档")
    if payload.subject == "identity" and payload.result != "verified" and target.publish_status in {"published","verified"}:
        target.publish_status = "pending_review"
        await session.execute(delete(db.PublicPosition).filter_by(spot_id=spot_id))
    source = await matching_source(session, spot_id, payload.source_id)
    if payload.subject in {"access", "position", "boarding"} and payload.result != "verified":
        await session.execute(delete(db.PublicPosition).where(db.PublicPosition.spot_id == spot_id))
    if payload.result in {"restricted", "closed"} and payload.subject == "access":
        spot = await session.get(FishingSpot, spot_id)
        spot.fishing_status = "restricted" if payload.result == "restricted" else "prohibited"
        if source.kind not in {"unverified", "community"}:
            spot.fishing_status_source = source.title + (" · " + source.url if source.url else "")
            spot.last_verified_at = datetime.now(timezone.utc).replace(tzinfo=None)
    if payload.result == "verified" and source.kind in {"unverified", "community"}:
        raise HTTPException(422, "该来源不足以标记为已核验")
    row = await add(session, db.SpotVerification, {**payload.model_dump(), "spot_id": spot_id,
                    "reviewer_id": admin.id, "verified_at": datetime.now(timezone.utc)})
    await session.commit()
    return fields(row)


@router.post("/spots/{spot_id}/observations")
async def observe(spot_id: int, payload: schema.Observation, session: AsyncSession = Depends(get_db)):
    spot = await locked(session, FishingSpot, spot_id)
    if spot.publish_status == "archived":
        raise HTTPException(409, "地点已归档")
    await matching_source(session, spot_id, payload.source_id)
    if payload.salinity_observed_at > datetime.now(timezone.utc):
        raise HTTPException(422, "实测时间不能在未来")
    row = await add(session, db.SalinityObservation, {**payload.model_dump(), "spot_id": spot_id})
    await session.commit()
    return fields(row)


@router.post("/species-aliases")
async def add_alias(payload: schema.Alias, session: AsyncSession = Depends(get_db)):
    normalized = unicodedata.normalize("NFKC", payload.name).casefold().strip()
    if payload.region_scope != "global" and not await session.scalar(select(db.SeaRegion.id).where(db.SeaRegion.code == payload.region_scope)):
        raise HTTPException(422, "别名地区不存在")
    if not await session.get(FishSpecies, payload.species_id):
        raise HTTPException(422, "鱼种不存在")
    key = dict(species_id=payload.species_id, region_scope=payload.region_scope, normalized_name=normalized)
    statement = insert(db.SpeciesAlias).values(**payload.model_dump(), normalized_name=normalized)
    await session.execute(statement.on_conflict_do_nothing(index_elements=list(key)))
    row = await session.scalar(select(db.SpeciesAlias).filter_by(**key))
    await session.commit()
    return fields(row)


@router.get("/species-aliases")
async def aliases(name: str = Query(min_length=1, max_length=80), region: str = "global",
                  session: AsyncSession = Depends(get_db)):
    normalized = unicodedata.normalize("NFKC", name).casefold().strip()
    rows = (await session.scalars(select(db.SpeciesAlias).where(db.SpeciesAlias.normalized_name == normalized,
             db.SpeciesAlias.region_scope.in_({"global", region})).order_by(db.SpeciesAlias.id))).all()
    scoped = [row for row in rows if row.region_scope == region]
    return [fields(row) for row in (scoped or rows)]


@router.put("/spots/{spot_id}/public-position")
async def approve_position(spot_id: int, payload: schema.Position, admin=Depends(require_admin_user),
                           session: AsyncSession = Depends(get_db)):
    spot = await session.get(FishingSpot, spot_id, with_for_update=True)
    if not spot or spot.publish_status == "archived":
        raise HTTPException(409, "地点不存在或已归档")
    row = await save_public_position(session, spot, payload, admin.id)
    await session.commit()
    return fields(row)


async def save_public_position(session, spot, payload: schema.Position, reviewer_id: int):
    spot_id = spot.id
    source = await matching_source(session, spot_id, payload.source_id)
    if source.kind in {"unverified", "community"} or payload.expires_at <= datetime.now(timezone.utc):
        raise HTTPException(422, "需要有效期和可核实的公开位置来源")
    if payload.accuracy == "point":
        private = await session.get(db.PrivatePosition, spot_id)
        if private:
            coordinates = (private.latitude, private.longitude) if private.source_id == source.id else ()
        else:
            coordinates = (spot.latitude, spot.longitude) if (
                spot.coordinate_crs == "WGS84" and (spot.catalog_data or {}).get("coordinate_accuracy") == "point") else ()
        if spot.fishing_status not in {"confirmed_fishing", "conditional_fishing"} or coordinates != (payload.latitude, payload.longitude):
            raise HTTPException(422, "点级坐标与准入资料不一致")
        for subject in ("access", "position"):
            query = select(db.SpotVerification).where(db.SpotVerification.spot_id == spot_id,
                    db.SpotVerification.subject == subject).order_by(db.SpotVerification.id.desc()).limit(1)
            latest = await session.scalar(query)
            if not latest or latest.result != "verified" or (subject == "position" and latest.source_id != source.id):
                raise HTTPException(422, "缺少有效的坐标或准入核验")
    return await session.merge(db.PublicPosition(spot_id=spot_id, reviewer_id=reviewer_id, **payload.model_dump()))


@router.delete("/spots/{spot_id}/public-position")
async def revoke_position(spot_id: int, session: AsyncSession = Depends(get_db)):
    await session.get(FishingSpot, spot_id, with_for_update=True)
    row = await session.get(db.PublicPosition, spot_id)
    if row:
        await session.delete(row)
    await session.commit()
    return {"revoked": True}


@router.put("/spots/{spot_id}/private-position")
async def private_position(spot_id: int, payload: schema.PrivatePosition, session: AsyncSession = Depends(get_db)):
    spot = await session.get(FishingSpot, spot_id, with_for_update=True)
    if not spot or spot.publish_status == "archived":
        raise HTTPException(409, "需要有效地点档案")
    source = await matching_source(session, spot_id, payload.source_id)
    if source.kind in {"unverified", "community"}:
        raise HTTPException(422, "需要可核实的点级来源")
    await session.execute(delete(db.PublicPosition).where(db.PublicPosition.spot_id == spot_id))
    row = await session.merge(db.PrivatePosition(spot_id=spot_id, **payload.model_dump()))
    await session.commit()
    return fields(row)


@router.post("/services/{service_id}/rates")
async def add_rate(service_id: int, payload: schema.Rate, session: AsyncSession = Depends(get_db)):
    if not await session.get(db.CharterService, service_id, with_for_update=True):
        raise HTTPException(404, "服务不存在")
    overlap = select(db.CharterRate.id).filter_by(service_id=service_id, kind=payload.kind,
        currency=payload.currency, unit=payload.unit).where(db.CharterRate.starts_on <= payload.ends_on,
        db.CharterRate.ends_on >= payload.starts_on,
        ~select(db.FleetReview.id).where(db.FleetReview.rate_id == db.CharterRate.id,
            db.FleetReview.approved.is_(False), db.FleetReview.retired_at.is_(None)).exists()).limit(1)
    if await session.scalar(overlap):
        raise HTTPException(409, "同一计价方式的有效期重叠")
    row = await add(session, db.CharterRate, {"service_id": service_id, **payload.model_dump()})
    await session.commit()
    return fields(row)


@router.get("/services/{service_id}/rates")
async def rates(service_id: int, session: AsyncSession = Depends(get_db)):
    rows = await session.scalars(select(db.CharterRate).filter_by(service_id=service_id).order_by(db.CharterRate.starts_on))
    return [fields(row) for row in rows]


async def locked(session, model, key):
    row = await session.get(model, key, with_for_update=True)
    if row is None:
        raise HTTPException(404, "资源不存在")
    return row


@router.put("/operators/{resource_id}")
async def edit_operator(resource_id: int, payload: schema.Operator, session: AsyncSession = Depends(get_db)):
    row = await locked(session, db.BoatOperator, resource_id)
    for key, value in payload.model_dump().items():
        setattr(row, key, value)
    await flush(session)
    await fleet.invalidate(session,"operators",row.id)
    await session.commit()
    return fields(row)


@router.delete("/operators/{resource_id}")
async def close_operator(resource_id: int, session: AsyncSession = Depends(get_db)):
    row = await locked(session, db.BoatOperator, resource_id)
    row.operating_status = "closed"
    await fleet.invalidate(session,"operators",row.id)
    await session.commit()
    return fields(row)


@router.put("/boats/{resource_id}")
async def edit_boat(resource_id: int, payload: schema.Boat, session: AsyncSession = Depends(get_db)):
    row = await locked(session, db.FishingBoat, resource_id)
    if row.operator_id != payload.operator_id:
        raise HTTPException(409, "变更船舶经营主体需要重新建档")
    used = await session.scalar(select(func.max(db.CharterService.passengers)).filter_by(boat_id=row.id, active=True))
    if payload.active and used and (payload.passenger_capacity is None or used > payload.passenger_capacity):
        raise HTTPException(409, "核载低于现有服务人数")
    for key, value in payload.model_dump().items():
        setattr(row, key, value)
    if not row.active:
        await session.execute(update(db.CharterService).where(db.CharterService.boat_id == row.id).values(active=False))
    await flush(session)
    await fleet.invalidate(session,"boats",row.id)
    await session.commit()
    return fields(row)


@router.delete("/boats/{resource_id}")
async def close_boat(resource_id: int, session: AsyncSession = Depends(get_db)):
    row = await locked(session, db.FishingBoat, resource_id)
    row.active = False
    await session.execute(update(db.CharterService).where(db.CharterService.boat_id == row.id).values(active=False))
    await fleet.invalidate(session,"boats",row.id)
    await session.commit()
    return fields(row)


@router.delete("/services/{service_id}")
async def close_service(service_id: int, session: AsyncSession = Depends(get_db)):
    row = await locked(session, db.CharterService, service_id)
    row.active = False
    await fleet.invalidate(session,"services",row.id)
    await session.commit()
    return fields(row)


def public_enabled():
    if not settings.SEA_PUBLIC_ENABLED:
        raise HTTPException(404, "海钓专区尚未开放")


public_router = APIRouter(prefix="/api/sea", tags=["sea"], dependencies=[Depends(public_enabled)])


@public_router.get("/spots")
async def discover(f: discovery.Filters = Depends(discovery.filters), offset: int = Query(0, ge=0),
                   limit: int = Query(30, ge=1, le=100), session: AsyncSession = Depends(get_db)):
    items, _ = await discovery.cards(session, f, offset, limit)
    return items


@public_router.get("/map")
async def public_map(west: float = Query(..., ge=-180, le=180), south: float = Query(..., ge=-90, le=90),
                     east: float = Query(..., ge=-180, le=180), north: float = Query(..., ge=-90, le=90),
                     zoom: int = Query(..., ge=1, le=18), f: discovery.Filters = Depends(discovery.filters),
                     session: AsyncSession = Depends(get_db)):
    return await discovery.map_data(session, f, west, south, east, north, zoom)


@public_router.get("/spots/{spot_id}")
async def discover_detail(spot_id: int, session: AsyncSession = Depends(get_db)):
    items, _ = await discovery.cards(session, discovery.Filters(), spot_id=spot_id, limit=1)
    if not items:
        raise HTTPException(404, "地点未公开")
    return items[0]


@public_router.get("/catches")
async def catches(f: sea_catches.CatchFilters = Depends(sea_catches.filters), offset: int = Query(0,ge=0),
                  limit: int = Query(30,ge=1,le=100), session: AsyncSession = Depends(get_db)):
    items,_ = await sea_catches.feed(session,f,offset,limit)
    return items
