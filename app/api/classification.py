import re
from pathlib import Path
import unicodedata
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, HttpUrl
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_db
from app.core.deps import get_current_user, require_admin_user, require_can_post_user
from app.core.fishing_taxonomy import DIMENSIONS, RELATED
from app.models import FishingSpot, User
from app.models.taxonomy import (
    ClassificationMerge, ClassificationProposal, ClassificationTerm, IceFishingEvidence, LINKS,
)
from app.schemas.taxonomy import TaxonomySelection
from app.services import fishing_taxonomy as taxonomy

router = APIRouter(prefix="/api/classifications", tags=["classifications"])
SPOT_DIMENSIONS = {"channel", "topic", "method", "water_type", "scene", "venue_type", "structure", "target_species"}


@router.get("")
async def list_terms(session: AsyncSession = Depends(get_db)):
    catalog = await taxonomy.dictionary(session, include_inactive=True)
    terms = [term for term in catalog if term["active"]]
    redirects = {term["key"]: term["redirect_key"] for term in catalog if term["redirect_key"]}
    keys = {term["key"] for term in terms}
    related = {}
    for source, values in RELATED.items():
        key = redirects.get(source, source)
        if key in keys:
            options = {redirects.get(item, item) for item in values} & keys
            related[key] = sorted(options | set(related.get(key, [])))
    return {"dimensions": DIMENSIONS, "terms": terms, "related": related, "redirects": redirects}


class ManageTerm(BaseModel):
    label: str = Field(min_length=1, max_length=80)
    english: str | None = Field(default=None, max_length=120)
    description: str | None = Field(default=None, max_length=500)
    icon: str | None = Field(default=None, pattern=r"^[a-z0-9_-]{1,80}$")
    cover: str | None = Field(default=None, pattern=r"^/static/images/fishing-3d/[a-z0-9_-]{1,80}\.webp$")
    parent_key: str | None = Field(default=None, max_length=96)
    biological_group: Literal["fish","cephalopod","other_aquatic"] | None = None
    aliases: list[str] = Field(default_factory=list, max_length=20)
    channels: list[str] = Field(default_factory=list, max_length=6)
    sort_order: int = Field(default=10, ge=0, le=9999)
    active: bool = True


@router.get("/admin", dependencies=[Depends(require_admin_user)])
async def admin_terms(session: AsyncSession = Depends(get_db)):
    counts = {}
    for owner, table in LINKS.items():
        rows = (await session.execute(select(table.c.term_key, func.count()).group_by(table.c.term_key))).all()
        for key, count in rows:
            counts.setdefault(key, {})[owner] = count
    unknown_tags = (await session.execute(text("""
        SELECT p.tag, COUNT(*) FROM posts p
        WHERE NOT EXISTS (SELECT 1 FROM posts_classification c WHERE c.owner_id = p.id)
        GROUP BY p.tag ORDER BY COUNT(*) DESC, p.tag LIMIT 100
    """))).all()
    return {"dimensions": DIMENSIONS, "terms": await taxonomy.dictionary(session, include_inactive=True),
            "counts": counts, "unclassified_legacy_post_tags": {tag: count for tag, count in unknown_tags}}


@router.put("/admin/{key}", dependencies=[Depends(require_admin_user)])
async def save_term(key: str, data: ManageTerm, session: AsyncSession = Depends(get_db)):
    if not re.fullmatch(r"[a-z_]{2,30}:[a-z][a-z0-9_]{1,60}", key):
        raise HTTPException(422, "分类编码无效")
    dimension = key.split(":", 1)[0]
    if dimension not in DIMENSIONS or dimension == "channel":
        raise HTTPException(422, "六个首页频道使用固定字典")
    await lock_dictionary(session)
    if dimension == "target_species" and not data.biological_group:
        raise HTTPException(422, "目标生物须明确所属类别")
    if dimension != "target_species" and data.biological_group:
        raise HTTPException(422, "仅目标生物可填写生物类别")
    if data.cover and not (Path(__file__).resolve().parents[1] / data.cover.lstrip("/")).is_file():
        raise HTTPException(422, "封面资源不存在")
    terms = {term["key"]: term for term in await taxonomy.dictionary(session, include_inactive=True)}
    parent = data.parent_key
    while parent:
        item = terms.get(parent)
        if parent == key or not item or item["dimension"] != dimension:
            raise HTTPException(422, "上级分类无效或形成循环")
        parent = item["parent_key"]
    if any(not value.strip() or len(value) > 100 for value in data.aliases) or not data.label.strip():
        raise HTTPException(422, "名称或别名无效")
    if any("channel:" + channel not in terms for channel in data.channels):
        raise HTTPException(422, "频道无效")
    values = data.model_dump()
    values["label"] = data.label.strip()
    values["aliases"] = sorted(set(alias.strip() for alias in data.aliases))
    values["channels"] = sorted(set(data.channels))
    names = taxonomy.aliases(values)
    if any(term["dimension"] == dimension and other != key and names & taxonomy.aliases(term)
           for other, term in terms.items()):
        raise HTTPException(409, "同维度名称或别名已被使用")
    term = await session.get(ClassificationTerm, key)
    if term:
        if term.redirect_key:
            raise HTTPException(409, "请先回退该分类的合并")
        if not data.active and any(item["redirect_key"] == key for item in terms.values()):
            raise HTTPException(409, "当前有历史分类指向此项，请先处理合并记录")
        for field, value in values.items():
            setattr(term, field, value)
    else:
        term = ClassificationTerm(key=key, dimension=dimension, **values)
        session.add(term)
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise HTTPException(409, "分类已存在") from None
    await session.refresh(term)
    return taxonomy.pack(term)


@router.put("/admin/spots/{spot_id}", dependencies=[Depends(require_admin_user)])
async def set_spot(spot_id: int, data: TaxonomySelection, session: AsyncSession = Depends(get_db)):
    spot = await session.scalar(select(FishingSpot).where(FishingSpot.id == spot_id).with_for_update())
    if not spot:
        raise HTTPException(404, "钓点不存在")
    await taxonomy.set_selection(session, "fishing_spots", spot_id, data, allowed=SPOT_DIMENSIONS)
    await session.commit()
    return {"classification": (await taxonomy.for_owners(session, "fishing_spots", [spot_id])).get(spot_id, [])}


class IceEvidence(BaseModel):
    status: str = Field(pattern=r"^(open_notice|restricted|unverified)$")
    source_url: HttpUrl
    verified_on: datetime


@router.put("/admin/spots/{spot_id}/ice", dependencies=[Depends(require_admin_user)])
async def save_ice_evidence(spot_id: int, data: IceEvidence, session: AsyncSession = Depends(get_db)):
    spot = await session.scalar(select(FishingSpot).where(FishingSpot.id == spot_id).with_for_update())
    if not spot:
        raise HTTPException(404, "钓点不存在")
    if data.verified_on.tzinfo is None or len(str(data.source_url)) > 500:
        raise HTTPException(422, "需要有效来源及带时区的核实时间")
    item = await session.get(IceFishingEvidence, spot_id)
    if not item:
        item = IceFishingEvidence(spot_id=spot_id)
        session.add(item)
    item.status = data.status
    item.source_url = str(data.source_url)
    item.verified_on = data.verified_on
    await session.commit()
    return {"status": data.status}




async def lock_dictionary(session):
    if session.bind.dialect.name == "postgresql":
        await session.execute(text("SELECT pg_advisory_xact_lock(12162026)"))


class NewProposal(BaseModel):
    dimension: str = Field(min_length=2, max_length=30)
    label: str = Field(min_length=2, max_length=80)
    note: str = Field(min_length=8, max_length=700)


def proposal_record(item):
    return {key: getattr(item, key) for key in (
        "id","dimension","label","note","status","term_key","review_note","created_at","reviewed_at"
    )}


def normalize(value):
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


@router.post("/suggestions", status_code=201)
async def suggest(data: NewProposal, user=Depends(require_can_post_user), session: AsyncSession = Depends(get_db)):
    label = data.label.strip()
    note = data.note.strip()
    if data.dimension not in DIMENSIONS or data.dimension == "channel" or len(label) < 2 or len(note) < 8:
        raise HTTPException(422, "请选择可扩展维度并说明新增原因")
    key = normalize(label)
    if len(key) > 160:
        raise HTTPException(422, "分类名称过长")
    await session.scalar(select(User.id).where(User.id == user.id).with_for_update())
    if (await session.scalar(select(func.count()).select_from(ClassificationProposal).where(
        ClassificationProposal.user_id == user.id, ClassificationProposal.status == "pending"
    ))) >= 5:
        raise HTTPException(409, "尚有待审核建议，最多同时保留五条")
    catalog = await taxonomy.dictionary(session, include_inactive=True)
    if any(key in {normalize(value) for value in taxonomy.aliases(term)}
           for term in catalog if term["dimension"] == data.dimension):
        raise HTTPException(409, "该名称已在字典或历史别名中使用")
    proposal = ClassificationProposal(user_id=user.id, dimension=data.dimension, label=label,
                                      normalized_label=key, note=note)
    session.add(proposal)
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise HTTPException(409, "您已提交过这个建议") from None
    await session.refresh(proposal)
    return proposal_record(proposal)


@router.get("/suggestions/mine")
async def my_suggestions(offset: int = Query(0, ge=0), limit: int = Query(10, ge=1, le=30),
                         user=Depends(get_current_user), session: AsyncSession = Depends(get_db)):
    rows = (await session.scalars(select(ClassificationProposal).where(ClassificationProposal.user_id == user.id)
             .order_by(ClassificationProposal.id.desc()).offset(offset).limit(limit))).all()
    return [proposal_record(item) for item in rows]


@router.get("/admin/suggestions")
async def list_suggestions(status: Literal["pending","accepted","rejected"] = "pending",
                           offset: int = Query(0, ge=0), limit: int = Query(30, ge=1, le=50),
                           admin=Depends(require_admin_user), session: AsyncSession = Depends(get_db)):
    rows = (await session.scalars(select(ClassificationProposal).where(ClassificationProposal.status == status)
             .order_by(ClassificationProposal.id.desc()).offset(offset).limit(limit))).all()
    return [proposal_record(item) for item in rows]


class ReviewProposal(BaseModel):
    status: Literal["accepted","rejected"]
    term_key: str | None = Field(default=None, max_length=96)
    note: str = Field(min_length=2, max_length=600)


@router.put("/admin/suggestions/{identifier}")
async def review_proposal(identifier: int, review: ReviewProposal, admin=Depends(require_admin_user),
                          session: AsyncSession = Depends(get_db)):
    await lock_dictionary(session)
    item = await session.get(ClassificationProposal, identifier, with_for_update=True)
    if not item:
        raise HTTPException(404, "分类建议不存在")
    if item.status != "pending":
        raise HTTPException(409, "分类建议已审核")
    if len(review.note.strip()) < 2:
        raise HTTPException(422, "请填写审核说明")
    if review.status == "accepted":
        term = await session.get(ClassificationTerm, review.term_key) if review.term_key else None
        if not term or not term.active or term.dimension != item.dimension:
            raise HTTPException(422, "通过时需选择同维度的启用分类")
        item.term_key = term.key
    item.status = review.status
    item.reviewer_id = admin.id
    item.review_note = review.note.strip()
    item.reviewed_at = datetime.now(timezone.utc)
    await session.commit()
    await session.refresh(item)
    return proposal_record(item)


class MergeRequest(BaseModel):
    source: str = Field(min_length=3, max_length=96)
    target: str = Field(min_length=3, max_length=96)


async def merge_terms(session, data):
    source = await session.get(ClassificationTerm, data.source)
    target = await session.get(ClassificationTerm, data.target)
    if (not source or not target or source.key == target.key or source.dimension != target.dimension
            or source.dimension == "channel" or not source.active or not target.active
            or source.biological_group != target.biological_group):
        raise HTTPException(422, "只能合并同维度的两条启用分类，频道保持固定")
    references = await session.scalar(select(ClassificationTerm.key).where(
        (ClassificationTerm.parent_key == source.key) | (ClassificationTerm.redirect_key == source.key)
    ).limit(1))
    if references:
        raise HTTPException(409, "来源仍作为上级或已有合并目标，请先处理这些关系")
    counts = {}
    for owner, links in LINKS.items():
        counts[owner] = await session.scalar(select(func.count()).select_from(links).where(links.c.term_key == source.key))
    return source, target, counts


@router.post("/admin/merges/preview")
async def preview_merge(data: MergeRequest, admin=Depends(require_admin_user), session: AsyncSession = Depends(get_db)):
    source, target, counts = await merge_terms(session, data)
    return {"source":taxonomy.pack(source), "target":taxonomy.pack(target), "counts":counts}


@router.post("/admin/merges")
async def apply_merge(data: MergeRequest, admin=Depends(require_admin_user), session: AsyncSession = Depends(get_db)):
    await lock_dictionary(session)
    source, target, counts = await merge_terms(session, data)
    source.active = False
    source.redirect_key = target.key
    event = ClassificationMerge(source_key=source.key, target_key=target.key, counts=counts, actor_id=admin.id)
    session.add(event)
    await session.commit()
    return {"id":event.id, "counts":counts, "source":source.key, "target":target.key}


@router.get("/admin/merges")
async def list_merges(offset: int = Query(0, ge=0), limit: int = Query(30, ge=1, le=50),
                      admin=Depends(require_admin_user), session: AsyncSession = Depends(get_db)):
    events = (await session.scalars(select(ClassificationMerge).order_by(ClassificationMerge.id.desc())
              .offset(offset).limit(limit))).all()
    return [dict(id=event.id, source=event.source_key, target=event.target_key, counts=event.counts,
                 created_at=event.created_at, reverted_at=event.reverted_at) for event in events]


@router.put("/admin/merges/{identifier}/revert")
async def reverse_merge(identifier: int, admin=Depends(require_admin_user), session: AsyncSession = Depends(get_db)):
    await lock_dictionary(session)
    event = await session.get(ClassificationMerge, identifier)
    if not event or event.reverted_at:
        raise HTTPException(404, "没有可回退的合并记录")
    source = await session.get(ClassificationTerm, event.source_key)
    if not source or source.redirect_key != event.target_key:
        raise HTTPException(409, "分类状态已变化，无法直接回退")
    source.redirect_key = None
    source.active = True
    event.reverted_at = datetime.now(timezone.utc)
    event.reverted_by = admin.id
    await session.commit()
    return {"id":identifier, "reverted":True}
