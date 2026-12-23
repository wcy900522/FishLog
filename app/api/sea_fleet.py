"""Explicit fleet publication and scoped grants on top of the existing resource manager."""
import re
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from pydantic import AwareDatetime, Field, model_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.api import sea
from app.core.config import get_db, settings
from app.core.deps import require_admin_user, require_can_post_user
from app.models import Comment, Post, sea as db
from app.schemas.sea import Input, Name, PositiveId
from app.services import sea_discovery, sea_fleet as fleet, spot_media
from app.services.spot_catalog import digest

admin = APIRouter(prefix="/api/admin/sea/fleet",
                  dependencies=[Depends(sea.enabled), Depends(require_admin_user)])
public = APIRouter(prefix="/api/sea", dependencies=[Depends(sea.public_enabled)])
Kind = Literal["operators", "boats", "services", "rates"]
Evidence = Annotated[str, Field(min_length=1, max_length=1000)]


class Decision(Input):
    version: str = Field(pattern=r"^[a-f0-9]{64}$")
    approved: bool
    evidence: Evidence
    expires_at: AwareDatetime
    photo_key: str | None = Field(None, pattern=r"^[a-f0-9]{32}$")


class Contact(Input):
    channel: Literal["phone", "wechat"]
    value: str = Field(min_length=2, max_length=80)
    grantor: Name
    evidence: Evidence
    service_id: PositiveId | None = None
    starts_at: AwareDatetime
    ends_at: AwareDatetime

    @model_validator(mode="after")
    def check(self):
        pattern = r"[+0-9][0-9 ()-]{4,28}[0-9]" if self.channel == "phone" else r"[a-zA-Z0-9_-]{2,80}"
        if not re.fullmatch(pattern, self.value) or self.ends_at <= self.starts_at:
            raise ValueError("请核对渠道值及授权起止时间")
        return self


class Feedback(Input):
    comment_id: PositiveId
    active: bool
    reviewed_content: str = Field(min_length=1, max_length=5000)


class Candidate(Input):
    name: Name
    region_id: PositiveId | None = None
    introduction: str = Field(min_length=1, max_length=1000)


async def review_state(session, kind, key):
    row = await sea.locked(session, fleet.MODELS[kind], key)
    data = sea.fields(row)
    if kind == "services":
        data["spot_ids"] = (await session.scalars(select(db.SpotServiceRelation.spot_id)
                                                  .where(db.SpotServiceRelation.service_id == key).order_by(db.SpotServiceRelation.spot_id))).all()
    review = await session.scalar(select(db.FleetReview).where(fleet.TARGETS[kind] == key)
                                  .order_by(db.FleetReview.id.desc()).limit(1))
    return row, dict(version=digest([data, review.id if review else None]), resource=data,
                     review=sea.fields(review) if review else None)


@admin.get("/{kind}/{key}/review")
async def review_info(kind: Kind, key: int, session: AsyncSession = Depends(get_db)):
    _, state = await review_state(session, kind, key)
    return state


@admin.post("/{kind}/{key}/review")
async def review(kind: Kind, key: int, body: Decision, session: AsyncSession = Depends(get_db), actor=Depends(require_admin_user)):
    row, state = await review_state(session, kind, key)
    if body.version != state["version"]:
        raise HTTPException(409, "资料或审核决定已更新，请刷新后复核")
    if kind == "rates":
        await sea.locked(session, db.CharterService, row.service_id)
        if body.approved:
            overlap = select(db.CharterRate.id).where(db.CharterRate.id != key,
                                                      db.CharterRate.service_id == row.service_id, db.CharterRate.kind == row.kind,
                                                      db.CharterRate.currency == row.currency, db.CharterRate.unit == row.unit,
                                                      db.CharterRate.starts_on <= row.ends_on, db.CharterRate.ends_on >= row.starts_on,
                                                      fleet.review_condition("rates")).limit(1)
            if await session.scalar(overlap):
                raise HTTPException(409, "同一时段已有核准报价")
    at = fleet.now()
    if body.approved and body.expires_at <= at:
        raise HTTPException(422, "核验有效期须晚于当前时间")
    if body.photo_key:
        asset = await session.get(db.SpotMedia, body.photo_key)
        if kind != "operators" or not asset or asset.kind != "fleet" or not asset.consent or not asset.approved:
            raise HTTPException(422, "请选择已授权并审核的船队图片")
    if body.approved and kind == "operators" and row.operating_status != "active":
        raise HTTPException(409, "请先确认经营主体营业状态")
    if body.approved and kind in ("boats", "services") and not row.active:
        raise HTTPException(409, "请先启用档案")
    await fleet.invalidate(session, kind, key)
    if kind == "operators":
        row.verification_status = "verified" if body.approved else "unverified"
    record = await sea.add(session, db.FleetReview, {fleet.TARGETS[kind].key: key, "reviewer_id": actor.id,
                                                     "reviewed_at": at, **body.model_dump(exclude={"version"})})
    await session.commit()
    return {"id": record.id, "approved": record.approved}


@admin.post("/photo")
async def photo(image: UploadFile = File(...), consent: bool = Form(...), actor=Depends(require_admin_user),
                session: AsyncSession = Depends(get_db)):
    return await spot_media.upload(session, image, "fleet", actor.id, consent)


@admin.post("/operators/{key}/contacts")
async def grant(key: int, body: Contact, session: AsyncSession = Depends(get_db), actor=Depends(require_admin_user)):
    await sea.locked(session, db.BoatOperator, key)
    if body.ends_at <= fleet.now():
        raise HTTPException(422, "授权已过期")
    if body.service_id and not await session.scalar(select(db.CharterService.id).join(db.FishingBoat)
                                                    .where(db.CharterService.id == body.service_id, db.FishingBoat.operator_id == key)):
        raise HTTPException(422, "服务须属于本经营主体")
    record = await sea.add(session, db.FleetContact, dict(operator_id=key, reviewer_id=actor.id, **body.model_dump()))
    await session.commit()
    return {"id": record.id}


@admin.get("/operators/{key}/contacts")
async def contacts(key: int, session: AsyncSession = Depends(get_db)):
    return [sea.fields(r) for r in (await session.scalars(select(db.FleetContact)
            .where(db.FleetContact.operator_id == key).order_by(db.FleetContact.id.desc()))).all()]


@admin.delete("/contacts/{key}")
async def revoke(key: int, session: AsyncSession = Depends(get_db), actor=Depends(require_admin_user)):
    record = await sea.locked(session, db.FleetContact, key)
    if record.revoked_at is None:
        record.revoked_at = fleet.now()
        record.revoked_by = actor.id
        await session.commit()
    return {"id": key, "revoked": True}


@admin.post("/operators/{key}/feedback")
async def feedback(key: int, body: Feedback, session: AsyncSession = Depends(get_db), actor=Depends(require_admin_user)):
    await sea.locked(session, db.BoatOperator, key)
    comment = await sea.locked(session, Comment, body.comment_id)
    if body.active and not await session.scalar(select(Post.id).where(Post.id == comment.post_id, Post.is_hidden.is_(False))):
        raise HTTPException(409, "原帖子尚未公开")
    if body.active and comment.content != body.reviewed_content:
        raise HTTPException(409, "原评论已变更，请重新核对内容")
    item = await session.scalar(select(db.FleetFeedback).filter_by(operator_id=key, comment_id=comment.id))
    if not item:
        item = db.FleetFeedback(operator_id=key, comment_id=comment.id)
        session.add(item)
    item.active = body.active
    item.reviewed_content = comment.content
    item.reviewer_id = actor.id
    item.reviewed_at = fleet.now()
    await session.commit()
    return {"id": item.id, "active": item.active}


@public.post("/operator-candidates", status_code=201, dependencies=[Depends(sea.enabled)])
async def suggest(body: Candidate, actor=Depends(require_can_post_user), session: AsyncSession = Depends(get_db)):
    row = await sea.add(session, db.BoatOperator, dict(**body.model_dump(), submitted_by=actor.id, operating_status="unknown", verification_status="pending"))
    await session.commit()
    return {"id": row.id, "status": "pending"}


def filters(request: Request, q: str = Query("", max_length=100), offset: int = Query(0, ge=0),
            limit: int = Query(24, ge=1, le=100)):
    region = request.query_params.get("region_id")
    if region and (not region.isascii() or not region.isdigit() or len(region) > 10 or not 0 < int(region) <= 2147483647):
        raise HTTPException(422, "地区无效")
    return dict(region_id=int(region) if region else None, q=q, offset=offset, limit=limit)


def add_routes(kind, router, templates=None):
    path = "/"+kind

    async def listing(request: Request, args: dict = Depends(filters), session: AsyncSession = Depends(get_db)):
        result = await fleet.directory(session, kind, **args)
        if templates is None:
            return result
        regions = await fleet.records(session, select(db.SeaRegion.id, db.SeaRegion.name).order_by(db.SeaRegion.name))
        return templates.TemplateResponse("sea_fleet_list.html", dict(request=request, kind=kind, labels=fleet.LABELS,
                                                                      page=kind, f=sea_discovery.Filters(), state={}, regions=regions, args=args, result=result, intake_enabled=settings.SEA_ADMIN_ENABLED))

    async def detail(key: int, request: Request, session: AsyncSession = Depends(get_db)):
        record = await fleet.detail(session, kind, key)
        if templates is None:
            return record
        return templates.TemplateResponse("sea_fleet_detail.html", dict(request=request, kind=kind, labels=fleet.LABELS,
                                                                        page=kind, f=sea_discovery.Filters(), state={}, item=record))

    router.add_api_route(path, listing, methods=["GET"], name="fleet_"+kind+"_list")
    router.add_api_route(path+"/{key}", detail, methods=["GET"], name="fleet_"+kind+"_detail")


for resource in fleet.LABELS:
    add_routes(resource, public)


def pages(templates):
    router = APIRouter(prefix="/sea", dependencies=[Depends(sea.public_enabled)], include_in_schema=False)
    for resource in fleet.LABELS:
        add_routes(resource, router, templates)
    return router
