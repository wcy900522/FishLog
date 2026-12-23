"""Sea catch publication and per-trip observations share existing identity, consent and media."""
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from fastapi import HTTPException, Request
from pydantic import BaseModel, Field, ValidationError, model_validator
from sqlalchemy import delete, func, select
from sqlalchemy.orm import selectinload

from app.core.config import settings
from app.models import CatchLog, FishingSpot, FishSpecies, User, sea as db
from app.schemas.sea import PositiveId
from app.services.public_spots import public_catch_condition, public_conditions, public_log
from app.services.spot_catalog import digest
from app.services.spot_media import allowed_urls

LOCAL = ZoneInfo("Asia/Shanghai")
FIELDS = ("method", "depth_m", "lure", "rig", "tide_source")
TIDES = dict(observed="现场观察", forecast="模型预报", reference="地区参考")


def local_date(value):
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(LOCAL).date()


def midnight(day):
    return datetime.combine(day, time.min, tzinfo=LOCAL).astimezone(timezone.utc).replace(tzinfo=None)


class CatchFilters(BaseModel):
    spot_id: PositiveId | None = None
    region_id: PositiveId | None = None
    species_id: PositiveId | None = None
    date_from: date | None = Field(None, ge=date(1900, 1, 1), le=date(9998, 12, 31))
    date_to: date | None = Field(None, ge=date(1900, 1, 1), le=date(9998, 12, 31))

    @model_validator(mode="after")
    def valid_dates(self):
        if self.date_from and self.date_to and self.date_from > self.date_to:
            raise ValueError("起止日期无效")
        return self


def filters(request: Request):
    try:
        return CatchFilters.model_validate({k: v for k, v in request.query_params.items() if v})
    except ValidationError:
        raise HTTPException(422, "请检查地区、鱼种和起止日期") from None


def submission_hash(body):
    fields = body.model_dump(mode="json", exclude={"request_key"})
    selection = fields.get("taxonomy")
    if not selection or not (selection["terms"] or selection["primary_channel"]):
        fields.pop("taxonomy", None)  # Preserve hashes of submissions made before classification.
    else:
        fields["taxonomy"]["terms"] = sorted(set(selection["terms"]))
    return digest(fields)


async def replay(session, user_id, body):
    if not body.request_key:
        return None
    # This existing submission ledger is shared by freshwater and sea trips.
    # The same author cannot create duplicate trips or race the daily award on a replay.
    await session.scalar(select(User.id).where(User.id == user_id).with_for_update())
    saved = await session.get(db.SeaCatchSubmission, (user_id, str(body.request_key)))
    if not saved:
        return None
    if saved.payload_hash != submission_hash(body):
        raise HTTPException(409, "此提交编号已用于另一份记录，请刷新查看已保存内容")
    return await session.get(CatchLog, saved.log_id)


async def store(session, log, profile):
    current = await session.get(db.SeaCatchProfile, log.id)
    if profile is None:
        if current:
            await session.delete(current)
        return
    if not settings.SEA_PUBLIC_ENABLED:
        raise HTTPException(404, "海钓专区尚未开放")
    if not await session.get(db.SeaSpotProfile, log.spot_id):
        raise HTTPException(422, "所选钓点没有海钓档案")
    ids = set(profile.species_ids)
    if ids:
        valid = (await session.scalars(select(FishSpecies.id).where(FishSpecies.id.in_(ids)).with_for_update(read=True))).all()
        if set(valid) != ids:
            raise HTTPException(422, "鱼种编号无效")
    if not current:
        current = db.SeaCatchProfile(log_id=log.id)
        session.add(current)
    for key in FIELDS:
        setattr(current, key, getattr(profile, key))
    await session.flush()
    await session.execute(delete(db.SeaCatchSpecies).where(db.SeaCatchSpecies.log_id == log.id))
    for species_id in sorted(ids):
        session.add(db.SeaCatchSpecies(log_id=log.id, species_id=species_id))


async def profiles(session, ids):
    if not ids:
        return {}
    rows = (await session.scalars(select(db.SeaCatchProfile).where(db.SeaCatchProfile.log_id.in_(ids)))).all()
    data = {row.log_id: {**{k: getattr(row, k) for k in FIELDS}, "species": []} for row in rows}
    if data:
        fish = select(db.SeaCatchSpecies.log_id, FishSpecies.id, FishSpecies.name).join(FishSpecies).where(
            db.SeaCatchSpecies.log_id.in_(list(data))).order_by(FishSpecies.id)
        for log_id, key, name in (await session.execute(fish)).all():
            data[log_id]["species"].append(dict(id=key, name=name))
    return data


def public_ids(f):
    query = (select(CatchLog.id).join(FishingSpot).join(db.SeaSpotProfile)
             .where(*public_conditions(), public_catch_condition()))
    if f.spot_id:
        query = query.where(CatchLog.spot_id == f.spot_id)
    if f.region_id:
        query = query.where(db.SeaSpotProfile.region_id == f.region_id)
    if f.species_id:
        query = query.where(CatchLog.id.in_(select(db.SeaCatchSpecies.log_id).where(
            db.SeaCatchSpecies.species_id == f.species_id)))
    if f.date_from:
        query = query.where(CatchLog.fishing_at >= midnight(f.date_from))
    if f.date_to:
        query = query.where(CatchLog.fishing_at < midnight(f.date_to+timedelta(days=1)))
    return query


async def feed(session, f, offset, limit):
    from app.api.logs import public_user_nickname
    query = (select(CatchLog, FishingSpot.name).join(FishingSpot).where(CatchLog.id.in_(public_ids(f)))
             .options(selectinload(CatchLog.user)).order_by(CatchLog.fishing_at.desc(), CatchLog.id.desc()))
    rows = (await session.execute(query.offset(offset).limit(limit+1))).all()
    page = rows[:limit]
    extra = await profiles(session, [log.id for log, _ in page])
    media = await allowed_urls(session, (r.photo_urls for r, _ in page), "logs")
    items = []
    for log, name in page:
        record = public_log(log, public_user_nickname(log.user), media)
        record.update(spot_name=name, fishing_date=local_date(log.fishing_at), sea_profile=extra.get(log.id))
        if record["sea_profile"]:
            record["tide"] = log.tide
        items.append(record)
    return items, len(rows) > limit


async def totals(session, f):
    query = select(func.count(CatchLog.id).label("trips"), func.sum(CatchLog.quantity).label("quantity"),
                   func.sum(CatchLog.weight).label("weight")).where(CatchLog.id.in_(public_ids(f)))
    return dict((await session.execute(query)).mappings().one())


async def review_snapshot(session, log):
    extra = (await profiles(session, [log.id])).get(log.id)
    media = await allowed_urls(session, [log.photo_urls], "logs")
    item = public_log(log, None, media)
    item.update(sea_profile=extra, tide=log.tide if extra else None)
    return dict(item=item, version=digest(item))
