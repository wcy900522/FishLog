from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.api import sea
from app.core.config import get_db
from app.core.deps import get_current_user, is_admin_user, require_admin_user
from app.models import CatchLog, FishSpecies, FishingSpot, sea as db
from app.services import sea_catches as catches, sea_discovery
from app.services.public_spots import public_conditions
from app.services.spot_catalog import visible

public = APIRouter(prefix="/api/sea", dependencies=[Depends(sea.public_enabled)])
admin = APIRouter(prefix="/api/admin/sea/catches",
                  dependencies=[Depends(sea.enabled), Depends(require_admin_user)])


@public.get("/spots/{spot_id}/catches")
async def spot_catches(spot_id: int, offset: int = Query(0, ge=0), limit: int = Query(30, ge=1, le=100),
                       session: AsyncSession = Depends(get_db)):
    if not await session.scalar(select(FishingSpot.id).join(db.SeaSpotProfile).where(FishingSpot.id == spot_id, *public_conditions())):
        raise HTTPException(404, "地点尚未公开")
    items, _ = await catches.feed(session, catches.CatchFilters(spot_id=spot_id), offset, limit)
    return items


@public.get("/records")
async def mine(offset: int = Query(0, ge=0), limit: int = Query(24, ge=1, le=100), user=Depends(get_current_user),
               session: AsyncSession = Depends(get_db)):
    query = (select(CatchLog.id, CatchLog.fishing_at, CatchLog.spot_id, CatchLog.species, CatchLog.quantity, CatchLog.weight,
                    FishingSpot.name, FishingSpot.publish_status, db.CatchPublication.consent, db.CatchPublication.reviewer_id)
             .select_from(CatchLog).join(FishingSpot).join(db.SeaSpotProfile).outerjoin(db.CatchPublication)
             .where(CatchLog.user_id == user.id).order_by(CatchLog.fishing_at.desc(), CatchLog.id.desc()))
    rows = (await session.execute(query.offset(offset).limit(limit+1))).mappings().all()
    items = []
    for row in rows[:limit]:
        item = dict(row)
        reviewed = item.pop("reviewer_id") is not None
        item.update(fishing_date=catches.local_date(
            item["fishing_at"]), approved=bool(reviewed and item["consent"]))
        items.append(item)
    return dict(items=items, has_more=len(rows) > limit)


@public.get("/catch-editor/{spot_id}")
async def editor(spot_id: int, log_id: int | None = None, user=Depends(get_current_user), session: AsyncSession = Depends(get_db)):
    spot = await session.get(FishingSpot, spot_id)
    log = await session.get(CatchLog, log_id) if log_id else None
    if log_id and (not log or (log.user_id != user.id and not is_admin_user(user))):
        raise HTTPException(404, "记录不存在")
    current = log is not None and log.spot_id == spot_id
    if not current and not visible(spot, user):
        raise HTTPException(404, "地点不存在")
    spot_profile = await session.get(db.SeaSpotProfile, spot_id)
    eligible = bool(spot_profile)
    data = (await catches.profiles(session, [log.id])).get(log.id) if eligible and current else None
    aliases=[]
    if eligible:
        region=await session.get(db.SeaRegion,spot_profile.region_id) if spot_profile.region_id else None
        rows=(await session.execute(select(db.SpeciesAlias.name,db.SpeciesAlias.species_id,db.SpeciesAlias.region_scope)
              .where(db.SpeciesAlias.region_scope.in_(['global']+([region.code] if region else []))).order_by(db.SpeciesAlias.id).limit(1000))).all()
        scoped={name for name,_,scope in rows if scope!='global'}
        aliases=[dict(name=name,species_id=key) for name,key,scope in rows if scope!='global' or name not in scoped]
    return dict(eligible=eligible, profile=data, aliases=aliases)


@admin.get("")
async def queue(offset: int = Query(0, ge=0), limit: int = Query(24, ge=1, le=100), session: AsyncSession = Depends(get_db)):
    query = (select(CatchLog.id, FishingSpot.name, CatchLog.fishing_at, db.CatchPublication.reviewer_id)
             .select_from(CatchLog).join(FishingSpot).join(db.SeaSpotProfile).join(db.CatchPublication)
             .where(db.CatchPublication.consent.is_(True)).order_by(db.CatchPublication.reviewer_id.is_not(None), CatchLog.id.desc()))
    rows = (await session.execute(query.offset(offset).limit(limit+1))).all()
    return dict(items=[dict(id=key, name=name, date=catches.local_date(when), approved=reviewer is not None)
                       for key, name, when, reviewer in rows[:limit]], has_more=len(rows) > limit)


@admin.get("/{key}")
async def inspect(key: int, session: AsyncSession = Depends(get_db)):
    log = await session.scalar(select(CatchLog).join(FishingSpot).join(db.SeaSpotProfile).join(db.CatchPublication)
                               .where(CatchLog.id == key, db.CatchPublication.consent.is_(True)))
    if not log:
        raise HTTPException(404, "没有已授权的记录")
    result = await catches.review_snapshot(session, log)
    result["photos"] = await review_photos(session, log)
    return result


async def review_photos(session, log):
    from app.services.public_spots import MEDIA_PATH
    keys = [url.rsplit("/", 1)[1] for url in (log.photo_urls or []) if isinstance(url, str) and
            MEDIA_PATH.fullmatch(url) and url.startswith("/media/logs/")]
    if not keys:
        return []
    images = (await session.scalars(select(db.SpotMedia).where(db.SpotMedia.key.in_(keys), db.SpotMedia.kind == "logs",
                                                               db.SpotMedia.owner_id == log.user_id, db.SpotMedia.consent.is_(True)))).all()
    return [dict(key=image.key, url="/media/logs/"+image.key, approved=image.approved) for image in images]


def pages(templates):
    router = APIRouter(dependencies=[Depends(sea.public_enabled)], include_in_schema=False)

    @router.get("/sea/catches")
    async def feed(request: Request, f: catches.CatchFilters = Depends(catches.filters), offset: int = Query(0, ge=0),
                   session: AsyncSession = Depends(get_db)):
        today = catches.local_date(datetime.now(timezone.utc))
        if not f.date_from and not f.date_to:
            f = f.model_copy(update=dict(date_from=today-timedelta(days=29), date_to=today))
        ids = catches.public_ids(catches.CatchFilters())
        fish = select(FishSpecies.id, FishSpecies.name).join(db.SeaCatchSpecies).where(
            db.SeaCatchSpecies.log_id.in_(ids)).distinct().order_by(FishSpecies.name)
        items, more = await catches.feed(session, f, offset, 24)
        return templates.TemplateResponse("sea_catches.html", dict(request=request, page="catches", f=sea_discovery.Filters(), state={},
                                                                   terms=f, items=items, more=more, offset=offset, total=await catches.totals(session, f),
                                                                   regions=(await session.execute(select(db.SeaRegion.id, db.SeaRegion.name).order_by(db.SeaRegion.name))).all(),
                                                                   fishes=(await session.execute(fish)).all(), methods=sea_discovery.METHODS, tides=catches.TIDES))

    @router.get("/sea/records")
    async def records(request: Request):
        return templates.TemplateResponse("sea_records.html", dict(request=request, page="records", f=sea_discovery.Filters(), state={}))

    return router


@public.get("/records/{log_id}/photos")
async def owner_photos(log_id: int, user=Depends(get_current_user), session: AsyncSession = Depends(get_db)):
    from app.services.public_spots import MEDIA_PATH
    log = await session.get(CatchLog, log_id)
    if not log or log.user_id != user.id:
        raise HTTPException(404, "记录不存在")
    keys = [u.rsplit("/", 1)[1] for u in log.photo_urls or [] if isinstance(u, str)
            and MEDIA_PATH.fullmatch(u) and u.startswith("/media/logs/")]
    rows = (await session.execute(select(db.SpotMedia.key, db.SpotMedia.consent, db.SpotMedia.approved)
                                  .where(db.SpotMedia.key.in_(keys), db.SpotMedia.kind == "logs", db.SpotMedia.owner_id == user.id))).mappings().all()
    return rows
