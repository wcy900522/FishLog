"""Shared public projections for the sea directory, spot cards and fleet routes."""
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from fastapi import HTTPException
from sqlalchemy import select, update
from app.core.config import settings
from app.models import Comment, FishingSpot, Post, sea as db
from app.services.public_spots import public_conditions

O, B, S, R = db.BoatOperator, db.FishingBoat, db.CharterService, db.CharterRate
REVIEW = db.FleetReview
MODELS = {"operators": O, "boats": B, "services": S, "rates": R}
TARGETS = {"operators": REVIEW.operator_id, "boats": REVIEW.boat_id,
           "services": REVIEW.service_id, "rates": REVIEW.rate_id}
LABELS = {"operators": "船长", "boats": "船舶", "services": "船钓服务"}
FIELDS = {
    "operators": ("id", "name", "region_id", "introduction"),
    "boats": ("id", "name", "operator_id", "boat_type", "length_m", "width_m", "horsepower", "passenger_capacity",
              "safety_equipment", "communications", "fish_finder", "other_equipment"),
    "services": ("id", "name", "boat_id", "region_id", "duration_minutes", "passengers", "included", "excluded", "booking_notes"),
    "rates": ("id", "service_id", "kind", "currency", "unit", "amount", "starts_on", "ends_on"),
}


def now():
    return datetime.now(timezone.utc)


def review_condition(kind):
    key = TARGETS[kind]
    return MODELS[kind].id.in_(select(key).where(key.is_not(None), REVIEW.approved.is_(True),
                               REVIEW.retired_at.is_(None), REVIEW.expires_at > now()))


async def invalidate(session, kind, key):
    await session.execute(update(REVIEW).where(TARGETS[kind] == key, REVIEW.retired_at.is_(None)).values(retired_at=now()))


def query(kind):
    model = MODELS[kind]
    stmt = select(*(getattr(model, k) for k in FIELDS[kind])).select_from(model)
    if kind == "rates":
        stmt = stmt.join(S, R.service_id == S.id)
    if kind in ("rates", "services"):
        stmt = stmt.join(B, S.boat_id == B.id).where(S.active.is_(True), review_condition("services"),
                                                     S.passengers.is_not(None), S.passengers <= B.passenger_capacity)
    if kind != "operators":
        stmt = stmt.join(O, B.operator_id == O.id).where(B.active.is_(True), review_condition("boats"))
    if kind in ("boats", "services"):
        stmt = stmt.add_columns(O.name.label("operator_name"))
    if kind == "services":
        stmt = stmt.add_columns(B.name.label("boat_name"), B.operator_id)
    if kind == "rates":
        today = now().astimezone(ZoneInfo("Asia/Shanghai")).date()
        stmt = stmt.where(review_condition("rates"), R.starts_on <= today, R.ends_on >= today)
        stamp = select(REVIEW.reviewed_at).where(REVIEW.rate_id == R.id, REVIEW.retired_at.is_(None),
                                                 REVIEW.approved.is_(True)).order_by(REVIEW.id.desc()).limit(1).correlate(R).scalar_subquery()
        stmt = stmt.add_columns(stamp.label("verified_at"), S.name.label("service_name"))
    area = S.region_id if kind in ("services", "rates") else O.region_id
    return (stmt.outerjoin(db.SeaRegion, db.SeaRegion.id == area).add_columns(db.SeaRegion.name.label("region_name"))
            .where(O.operating_status == "active", O.verification_status == "verified", review_condition("operators")))


def spot_services():
    rel = db.SpotServiceRelation
    return (query("services").join(rel, rel.service_id == S.id)
            .with_only_columns(rel.spot_id, S.id, S.name))


async def records(session, stmt):
    return [dict(row) for row in (await session.execute(stmt)).mappings()]


async def directory(session, kind, region_id=None, q=None, offset=0, limit=24):
    stmt = query(kind)
    if region_id is not None:
        stmt = stmt.where((S.region_id if kind == "services" else O.region_id) == region_id)
    if q:
        stmt = stmt.where(MODELS[kind].name.contains(q.strip(), autoescape=True))
    model = MODELS[kind]
    items = await records(session, stmt.with_only_columns(model.id, model.name, stmt.selected_columns.region_name)
                          .order_by(model.id).offset(offset).limit(limit+1))
    return {"items": items[:limit], "offset": offset, "limit": limit, "has_more": len(items) > limit}


async def public_contacts(session, operator_id, service_id):
    if not settings.SEA_CONTACTS_PUBLIC_ENABLED:
        return []
    contact = db.FleetContact
    at = now()
    return await records(session, select(contact.channel, contact.value).where(contact.operator_id == operator_id,
                                                                               contact.service_id == service_id, contact.revoked_at.is_(
                                                                                   None), contact.starts_at <= at,
                                                                               contact.ends_at > at).distinct().order_by(contact.channel, contact.value))


async def linked_spots(session, service_ids):
    rel = db.SpotServiceRelation
    return await records(session, select(FishingSpot.id, FishingSpot.name).join(rel, rel.spot_id == FishingSpot.id)
                         .where(rel.service_id.in_(service_ids), *public_conditions()).distinct().order_by(FishingSpot.id))


async def detail(session, kind, key):
    model = MODELS[kind]
    items = await records(session, query(kind).where(model.id == key))
    if not items:
        raise HTTPException(404, "资料尚未公开")
    item = items[0]
    operator_id = key if kind == "operators" else item.get("operator_id")
    boat_id = key if kind == "boats" else item.get("boat_id")
    services = query("services")
    if kind == "services":
        services = services.where(S.id == key)
    elif kind == "boats":
        services = services.where(S.boat_id == key)
    else:
        item["boats"] = await records(session, query("boats").with_only_columns(B.id, B.name, B.passenger_capacity)
                                      .where(B.operator_id == key).order_by(B.id))
        services = services.where(O.id == key)
        feedback = db.FleetFeedback
        item["feedback"] = await records(session, select(Comment.post_id, Comment.content, Comment.created_at)
                                         .join(feedback, feedback.comment_id == Comment.id).join(Post, Post.id == Comment.post_id).where(feedback.operator_id == key, feedback.active.is_(True), Post.is_hidden.is_(False),
                                                                                                  Comment.content == feedback.reviewed_content).order_by(Comment.created_at.desc(), Comment.id.desc()).limit(20))
        media = db.SpotMedia
        photo = await session.scalar(select(media.key).join(REVIEW, REVIEW.photo_key == media.key)
                                     .where(REVIEW.operator_id == key, REVIEW.approved.is_(True), REVIEW.retired_at.is_(None), REVIEW.expires_at > now(),
                                            media.kind == "fleet", media.consent.is_(True), media.approved.is_(True)).limit(1))
        if photo:
            item["image_url"] = "/media/fleet/"+photo
    service_ids = services.with_only_columns(S.id)
    item["spots"] = await linked_spots(session, service_ids)
    rates = query("rates").where(R.service_id.in_(service_ids)).order_by(R.service_id, R.kind, R.id)
    item["rates"] = await records(session, rates)
    if kind != "services":
        item["services"] = await records(session, services.with_only_columns(S.id, S.name, B.name.label("boat_name")).order_by(S.id))
    if kind in ("operators", "services"):
        channels = await public_contacts(session, operator_id, key if kind == "services" else None)
        if channels:
            item["contacts"] = channels
    return item
