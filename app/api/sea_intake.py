import csv
import io
import json
from datetime import datetime, timezone
from typing import Literal
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import Response
from pydantic import Field
from sqlalchemy import select, delete
from sqlalchemy.ext.asyncio import AsyncSession
from app.api import sea
from app.core.config import get_db
from app.core.deps import require_admin_user
from app.models import FishingSpot, SpotImportBatch, SpotReview
from app.models import sea as db
from app.schemas import sea as schema
from app.services import sea_sheet as sheet, sea_import as intake
from app.services.spot_catalog import digest, snapshot

router = APIRouter(prefix="/api/admin/sea", tags=["sea-intake"],
                   dependencies=[Depends(require_admin_user), Depends(sea.enabled)])


@router.post("/imports/columns")
async def columns(file: UploadFile = File(...)):
    try:
        headers, rows = sheet.spreadsheet(await file.read(sheet.MAX_BYTES+1), file.filename or "")
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    return {"headers": headers, "mapping": sheet.suggested(headers), "fields": sheet.LABELS, "count": len(rows)}


@router.post("/imports/preview")
async def preview(file: UploadFile = File(...), mapping: str | None = Form(None),
                  session: AsyncSession = Depends(get_db), admin=Depends(require_admin_user)):
    try:
        parsed = json.loads(mapping) if mapping is not None else None
        if parsed is not None and (not isinstance(parsed, dict) or any(not isinstance(x, str) for x in parsed.values())):
            raise ValueError("字段映射必须为列名与目标字段的对应表")
        return await intake.preview(session, await file.read(sheet.MAX_BYTES+1), file.filename or "", parsed, admin.id)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None


@router.get("/imports")
async def batches(offset: int = Query(0, ge=0), session: AsyncSession = Depends(get_db)):
    rows = await session.scalars(select(SpotImportBatch).where(SpotImportBatch.summary["kind"].as_string() == intake.KIND)
                                 .order_by(SpotImportBatch.created_at.desc(), SpotImportBatch.id).offset(offset).limit(30))
    return [{k: v for k, v in intake.info(b).items() if k not in {"headers", "mapping", "rows", "errors"}} for b in rows]


@router.get("/imports/{key}")
async def batch(key: str, session: AsyncSession = Depends(get_db)):
    return intake.info(await intake.get_batch(session, key))


class Confirmation(schema.Input):
    preview_hash: str = Field(pattern=r"^[0-9a-f]{64}$")


@router.post("/imports/{key}/apply")
async def apply(key: str, body: Confirmation, session: AsyncSession = Depends(get_db), admin=Depends(require_admin_user)):
    return await intake.apply_batch(session, key, body.preview_hash, admin.id)


@router.post("/imports/{key}/rollback")
async def rollback(key: str, dry_run: bool = True, session: AsyncSession = Depends(get_db), admin=Depends(require_admin_user)):
    return await intake.rollback(session, key, dry_run, admin.id)


@router.get("/imports/{key}/errors.csv")
async def download(key: str, session: AsyncSession = Depends(get_db)):
    b = await intake.get_batch(session, key)
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    headers = b.summary["headers"]
    writer.writerow(["文件行号", "错误"]+[sheet.safe_csv(v) for v in headers])
    errors = {e["line"]: e["error"] for e in b.summary["errors"]}
    for line, row in b.entries["failed_rows"]:
        writer.writerow([line, sheet.safe_csv(errors[line])]+[sheet.safe_csv(row.get(h)) for h in headers])
    return Response(output.getvalue().encode("utf-8-sig"), media_type="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="sea-import-errors.csv"', "Cache-Control": "no-store"})


@router.get("/spots")
async def spots(status: Literal["draft", "pending_review", "verified", "published", "outdated", "archived"] | None = None, keyword: str = "",
                offset: int = Query(0, ge=0), session: AsyncSession = Depends(get_db)):
    query = select(FishingSpot, db.SeaSpotProfile.role).join(db.SeaSpotProfile)
    if status:
        query = query.where(FishingSpot.publish_status == status)
    if keyword:
        query = query.where(FishingSpot.name.contains(keyword, autoescape=True))
    rows = await session.execute(query.order_by(FishingSpot.id.desc()).offset(offset).limit(50))
    return [{"id": s.id, "name": s.name, "province": s.province, "city": s.city, "district": s.district,
             "role": role, "status": s.publish_status} for s, role in rows]


async def managed_spot(session, key, lock=False):
    q = select(FishingSpot).where(FishingSpot.id == key)
    if lock:
        q = q.with_for_update().execution_options(populate_existing=True)
    spot = await session.scalar(q)
    if not spot or not await session.get(db.SeaSpotProfile, key):
        raise HTTPException(404, "海钓档案不存在")
    return spot


async def dossier(session, spot):
    profile = await sea.profile(spot.id, session)
    sources = (await session.scalars(select(db.SpotSource).filter_by(spot_id=spot.id).order_by(db.SpotSource.id))).all()
    reviews = (await session.scalars(select(db.SpotVerification).filter_by(spot_id=spot.id).order_by(db.SpotVerification.id))).all()
    ref = (spot.catalog_data or {}).get("intake_area_reference")
    return {"id": spot.id, "name": spot.name, "province": spot.province, "city": spot.city, "district": spot.district,
            "status": spot.publish_status, "description": spot.description, "profile": profile, "area_reference": ref,
            "sources": [sea.fields(s) for s in sources], "verifications": [sea.fields(v) for v in reviews],
            "version": digest([snapshot(spot), profile, [sea.fields(s) for s in sources], [sea.fields(v) for v in reviews]])}


@router.get("/spots/{key}/dossier")
async def detail(key: int, session: AsyncSession = Depends(get_db)):
    return await dossier(session, await managed_spot(session, key))


class Revision(schema.Candidate):
    version: str
    reason: str = Field(min_length=1, max_length=500)
    description: str | None = Field(None, max_length=2000)


async def check_version(session, spot, version):
    if (await dossier(session, spot))["version"] != version:
        raise HTTPException(409, "资料已变化，请重新加载")


def audit(session, spot, admin, before, reason):
    session.add(SpotReview(spot_id=spot.id, user_id=admin.id, reviewer_id=admin.id, reviewed_at=datetime.utcnow(),
                status="accepted", reason=reason, before_snapshot=before, proposal=snapshot(spot)))


@router.put("/spots/{key}/dossier")
async def edit(key: int, body: Revision, session: AsyncSession = Depends(get_db), admin=Depends(require_admin_user)):
    spot = await managed_spot(session, key, True)
    await check_version(session, spot, body.version)
    if spot.publish_status == "archived":
        raise HTTPException(409, "已归档地点不能修改")
    before = snapshot(spot)
    p = body.profile
    if p.island_id:
        island = await session.get(db.SeaRegion, p.island_id)
        if not island or island.kind != "island":
            raise HTTPException(422, "请选择已登记海岛")
    for k in ("name", "province", "city", "district", "description"):
        setattr(spot, k, getattr(body, k))
    spot.water_environment = p.water_environment
    spot.publish_status = "pending_review"
    profile = await session.get(db.SeaSpotProfile, key)
    for k, v in p.model_dump(exclude=set(sea.ASSOCIATIONS) | {"water_environment"}).items():
        setattr(profile, k, v)
    await session.execute(delete(db.PublicPosition).filter_by(spot_id=key))
    for field, (model, column) in sea.ASSOCIATIONS.items():
        await session.execute(delete(model).filter_by(spot_id=key))
        await sea.attach(session, model, "spot_id", key, column, getattr(p, field))
    previous = await session.scalar(select(db.SpotVerification).filter_by(spot_id=key, subject="identity")
                                    .order_by(db.SpotVerification.id.desc()).limit(1))
    if previous and previous.result == "verified":
        session.add(db.SpotVerification(spot_id=key, source_id=previous.source_id, reviewer_id=admin.id,
                    verified_at=datetime.now(timezone.utc), subject="identity", result="pending", notes=body.reason))
    audit(session, spot, admin, before, body.reason)
    await sea.flush(session)
    await session.commit()
    return await dossier(session, spot)


class Decision(schema.Input):
    status: Literal["verified", "published", "pending_review", "archived"]
    version: str
    reason: str = Field(min_length=1, max_length=500)
    rights_reviewed: bool = False


@router.post("/spots/{key}/decision")
async def decide(key: int, body: Decision, session: AsyncSession = Depends(get_db), admin=Depends(require_admin_user)):
    spot = await managed_spot(session, key, True)
    await check_version(session, spot, body.version)
    if spot.publish_status == "archived":
        raise HTTPException(409, "地点已归档")
    if body.status in {"verified", "published"}:
        identity = await session.scalar(select(db.SpotVerification).filter_by(spot_id=key, subject="identity")
                                        .order_by(db.SpotVerification.id.desc()).limit(1))
        if not identity or identity.result != "verified":
            raise HTTPException(422, "需要有效的地点身份核验")
    if body.status == "published":
        catalog = spot.catalog_data or {}
        if (not body.rights_reviewed or spot.publish_status != "verified" or catalog.get("sensitive")
                or spot.fishing_status in {"restricted", "prohibited"} or catalog.get("operating_status") == "closed"
                or (catalog.get("next_review_at") or "9999") < datetime.utcnow().date().isoformat()):
            raise HTTPException(422, "请复核公开授权、有效期、准入限制及已核验状态")
    before = snapshot(spot)
    spot.publish_status = body.status
    if body.status != "published":
        await session.execute(delete(db.PublicPosition).filter_by(spot_id=key))
    audit(session, spot, admin, before, body.reason)
    await session.commit()
    return await dossier(session, spot)


@router.put("/areas/{key}")
async def area_edit(key: int, body: schema.Area, session: AsyncSession = Depends(get_db)):
    area = await sea.locked(session, db.SeaArea, key)
    if body.code != area.code or body.parent_id != area.parent_id:
        raise HTTPException(409, "已有海域的代码和上级须保留")
    area.name = body.name
    await session.commit()
    return sea.fields(area)


@router.put("/regions/{key}")
async def region_edit(key: int, body: schema.Region, session: AsyncSession = Depends(get_db)):
    region = await sea.locked(session, db.SeaRegion, key)
    if (region.code, region.kind, region.parent_id) != (body.code, body.kind, body.parent_id):
        raise HTTPException(409, "已有地区的代码、层级和类型须保留")
    for k in ("name", "province", "city", "district"):
        setattr(region, k, getattr(body, k))
    await session.execute(delete(db.AreaRegion).filter_by(region_id=key))
    await sea.attach(session, db.AreaRegion, "region_id", key, "area_id", body.area_ids)
    await session.commit()
    return {**sea.fields(region), "area_ids": body.area_ids}


@router.get("/regions/{key}/areas")
async def region_areas(key: int, session: AsyncSession = Depends(get_db)):
    return (await session.scalars(select(db.AreaRegion.area_id).filter_by(region_id=key).order_by(db.AreaRegion.area_id))).all()
