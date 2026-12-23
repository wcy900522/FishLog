from app.services.public_spots import public_conditions
import json
from datetime import datetime
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, Query
from sqlalchemy import select, delete
from sqlalchemy.orm import undefer
from app.models.sea import SeaSpotProfile, PublicPosition
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.config import get_db
from app.core.deps import require_admin_user, get_current_user
from app.models import FishingSpot, SpotImportBatch, SpotReview
from app.api.spots import build_spot_response
from app.repositories import FishingSpotRepository
from app.schemas.spot_catalog import Correction, ReviewDecision
from app.schemas import FishingSpotCreate
from app.services.spot_location import persistence_values
from app.services.spot_catalog import (parse_file, import_candidates, rollback_batch, snapshot, digest,
                                       apply_values, publication_errors, visible, MAX_BYTES)

router = APIRouter(prefix='/api/spot-catalog', tags=['spot-catalog'])


@router.get('/directory')
async def directory(session: AsyncSession = Depends(get_db)):
    rows = (await session.execute(select(FishingSpot.province, FishingSpot.city, FishingSpot.district, FishingSpot.coastal_area)
                                 .where(*public_conditions()).distinct())).all()
    return [{'province': r[0], 'city': r[1], 'district': r[2], 'coastal_area': r[3]} for r in rows]


@router.post('/import')
async def import_file(file: UploadFile = File(...), dry_run: bool = True, preview_hash: str | None = None,
                      admin=Depends(require_admin_user), session: AsyncSession = Depends(get_db)):
    try:
        rows = parse_file(await file.read(MAX_BYTES + 1), file.filename or '')
        report = await import_candidates(session, rows, admin.id, dry_run, preview_hash)
        if not report['valid']:
            await session.rollback()
        return report
    except (ValueError, UnicodeError, KeyError, TypeError) as exc:
        await session.rollback()
        raise HTTPException(422, str(exc)[:1500])
    except IntegrityError:
        await session.rollback()
        raise HTTPException(409, '导入与其他编辑冲突，请重新预览')


@router.get('/queue')
async def queue(status: str = 'pending_review', offset: int = Query(0, ge=0), admin=Depends(require_admin_user),
                session: AsyncSession = Depends(get_db), catalog_only: bool = False, spot_id: int | None = None):
    query=select(FishingSpot).where(~FishingSpot.id.in_(select(SeaSpotProfile.spot_id)))
    query=query.where(FishingSpot.id==spot_id) if spot_id else query.where(FishingSpot.publish_status==status)
    if catalog_only:
        query=query.where(FishingSpot.catalog_key.is_not(None))
    spots=(await session.scalars(query.order_by(FishingSpot.id).offset(offset).limit(100))).all()
    return [{**build_spot_response(s), 'review_hash': digest(snapshot(s)), 'publication_errors': publication_errors(s)} for s in spots]


@router.get('/batches')
async def batches(admin=Depends(require_admin_user), session: AsyncSession = Depends(get_db)):
    rows = (await session.execute(select(SpotImportBatch).where(SpotImportBatch.summary["kind"].as_string().is_(None)).order_by(SpotImportBatch.created_at.desc()).limit(30))).scalars().all()
    return [{'id': b.id, 'summary': b.summary, 'status': b.status, 'created_at': b.created_at} for b in rows]


@router.post('/batches/{batch_id}/rollback')
async def rollback(batch_id: str, dry_run: bool = True, admin=Depends(require_admin_user), session: AsyncSession = Depends(get_db)):
    try:
        return await rollback_batch(session, batch_id, dry_run)
    except ValueError as exc:
        raise HTTPException(409, str(exc))


@router.put('/{spot_id}/review')
async def review(spot_id: int, decision: ReviewDecision, admin=Depends(require_admin_user), session: AsyncSession = Depends(get_db)):
    spot = (await session.execute(select(FishingSpot).where(FishingSpot.id == spot_id).with_for_update())).scalar_one_or_none()
    if not spot:
        raise HTTPException(404, '地点不存在')
    if await session.get(SeaSpotProfile,spot_id):
        raise HTTPException(409,"海钓档案请在海钓资源管理中审核")
    before = snapshot(spot)
    if digest(before) != decision.expected_hash:
        raise HTTPException(409, '资料已变更，请重新加载')
    if decision.candidate:
        if not spot.catalog_key or decision.candidate.catalog_key != spot.catalog_key or spot.user_id is not None:
            raise HTTPException(409, '不能替换地点标识或将用户地点转为导入资料')
        if decision.candidate.parent_id != spot.parent_id:
            raise HTTPException(422, '层级变更请先通过导入校验')
        apply_values(spot, decision.candidate.model_dump(mode='json'))
    if decision.publish_status in {'verified', 'published'}:
        errors = publication_errors(spot)
        if errors:
            await session.rollback()
            raise HTTPException(422, errors)
    await session.execute(delete(PublicPosition).where(PublicPosition.spot_id == spot_id))
    spot.publish_status = decision.publish_status
    session.add(SpotReview(spot_id=spot.id, user_id=admin.id, reviewer_id=admin.id, status='accepted',
                           reason=decision.reason, before_snapshot=before, proposal=snapshot(spot), reviewed_at=datetime.utcnow()))
    await session.commit()
    return build_spot_response(spot)


@router.post('/{spot_id}/corrections')
async def correction(spot_id: int, data: Correction, user=Depends(get_current_user), session: AsyncSession = Depends(get_db)):
    spot = await session.get(FishingSpot, spot_id)
    if not visible(spot, user):
        raise HTTPException(404, '地点不存在')
    pending = (await session.execute(select(SpotReview.id).where(SpotReview.spot_id == spot_id, SpotReview.user_id == user.id,
                                                               SpotReview.status == 'pending_review').limit(1))).first()
    if pending:
        raise HTTPException(409, '已有待审核反馈，请等待处理')
    item = SpotReview(spot_id=spot_id, user_id=user.id, reason=data.reason)
    session.add(item)
    await session.commit()
    return {'id': item.id, 'status': item.status}


@router.get('/corrections')
async def corrections(admin=Depends(require_admin_user), session: AsyncSession = Depends(get_db)):
    rows = (await session.execute(select(SpotReview).where(SpotReview.status == 'pending_review').order_by(SpotReview.id).limit(100))).scalars().all()
    return [{'id': r.id, 'spot_id': r.spot_id, 'reason': r.reason, 'proposal': r.proposal, 'created_at': r.created_at} for r in rows]


@router.post('/corrections/{review_id}')
async def resolve_correction(review_id: int, accepted: bool = False, admin=Depends(require_admin_user), session: AsyncSession = Depends(get_db)):
    item = (await session.execute(select(SpotReview).where(SpotReview.id == review_id).with_for_update())).scalar_one_or_none()
    if not item or item.status != 'pending_review':
        raise HTTPException(409, '反馈不存在或已处理')
    if accepted and item.proposal:
        spot = (await session.execute(select(FishingSpot).where(FishingSpot.id == item.spot_id).with_for_update()
                                      .options(undefer(FishingSpot.water_environment)))).scalar_one()
        if snapshot(spot) != item.before_snapshot or spot.catalog_key:
            raise HTTPException(409, '原资料已变更或属于资料库，请重新审核')
        data = FishingSpotCreate.model_validate(item.proposal)
        if data.coordinate_crs != 'WGS84' or data.coordinate_source == 'legacy_unverified':
            raise HTTPException(422, '坐标需重新核实')
        if data.latitude is None or data.longitude is None:
            raise HTTPException(422, "待审核位置缺少有效坐标")
        if not await FishingSpotRepository.can_change_water_type(session, spot, data.water_type):
            raise HTTPException(422, "已进入海钓目录的钓点请选择海水或河口咸淡水")
        await session.execute(delete(PublicPosition).where(PublicPosition.spot_id == spot.id))
        values = persistence_values(data, spot)
        values.pop("water_type")
        apply_values(spot, values)
        await FishingSpotRepository.set_water_type(session, spot, data.water_type)
    item.status = 'accepted' if accepted else 'rejected'
    item.reviewer_id, item.reviewed_at = admin.id, datetime.utcnow()
    await session.commit()
    return {'status': item.status, 'message': '反馈已处理；文字纠错不自动覆盖资料，请在地点审核中修订'}
