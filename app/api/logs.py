from fastapi import APIRouter, Query, Depends, File, Form, HTTPException, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession
from datetime import datetime
from typing import List
from app.core.config import get_db
from app.core.deps import get_current_user, is_root_admin_user, require_admin_user
from app.models import CatchLog
from app.models.sea import CatchPublication
from app.schemas import CatchLogResponse, CatchLogCreate, CatchLogUpdate
from app.services import RecordService, spot_media
from app.services.public_spots import public_log
from app.services import sea_catches
from app.models.sea import SeaCatchProfile

router = APIRouter(prefix="/api/logs", tags=["logs"])


@router.get('/submission/{request_key}')
async def submission(request_key: str,user=Depends(get_current_user),session:AsyncSession=Depends(get_db)):
    from uuid import UUID
    from app.models.sea import SeaCatchSubmission
    try: key=str(UUID(request_key))
    except ValueError: raise HTTPException(422,'提交编号无效')
    saved=await session.get(SeaCatchSubmission,(user.id,key))
    return {'saved':bool(saved),'id':saved.log_id if saved else None}


def public_user_nickname(user) -> str | None:
    if not user:
        return None
    if is_root_admin_user(user):
        return "管理员发布"
    return user.nickname


@router.get("/public", response_model=List[CatchLogResponse])
async def get_public_logs(
    spot_id: int | None = None,
    species: str | None = None,
    bait: str | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=100),
    session: AsyncSession = Depends(get_db),
):
    logs = await RecordService.list_public_records(session, spot_id=spot_id, species=species, bait=bait,
                                                   date_from=date_from, date_to=date_to, offset=offset, limit=limit)
    media = await spot_media.allowed_urls(session, (log.photo_urls for log in logs), "logs")
    return [public_log(log, public_user_nickname(log.user), media) for log in logs]


@router.get("", response_model=List[CatchLogResponse])
async def get_user_logs(
    spot_id: int | None = None,
    species: str | None = None,
    bait: str | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=100),
    user = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    return await RecordService.list_records(
        session,
        user,
        spot_id=spot_id,
        species=species,
        bait=bait,
        date_from=date_from,
        date_to=date_to, offset=offset, limit=limit,
    )

@router.post("", response_model=CatchLogResponse)
async def create_log(
    log_data: CatchLogCreate,
    user = Depends(get_current_user),
    session: AsyncSession = Depends(get_db)
):
    try:
        return await RecordService.create_record(session, user, log_data)
    except ValueError:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Spot not found")


@router.post("/images")
async def upload_log_image(
    image: UploadFile = File(...),
    consent: bool = Form(False),
    session: AsyncSession = Depends(get_db),
    user = Depends(get_current_user),
):
    return await spot_media.upload(session, image, "logs", user.id, consent)


@router.get("/{log_id}", response_model=CatchLogResponse)
async def get_log(log_id: int, user = Depends(get_current_user), session: AsyncSession = Depends(get_db)):
    log = await RecordService.get_record(session, user, log_id)
    if not log:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Log not found")

    return log

@router.put("/{log_id}", response_model=CatchLogResponse)
async def update_log(
    log_id: int,
    log_data: CatchLogUpdate,
    user = Depends(get_current_user),
    session: AsyncSession = Depends(get_db)
):
    try:
        updated_log = await RecordService.update_record(session, user, log_id, log_data)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    if not updated_log:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Log not found")
    return updated_log

@router.delete("/{log_id}")
async def delete_log(log_id: int, user = Depends(get_current_user), session: AsyncSession = Depends(get_db)):
    deleted = await RecordService.delete_record(session, user, log_id)
    if not deleted:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Log not found")
    return {"detail": "Log deleted successfully"}


@router.get("/{log_id}/publication")
async def publication_state(log_id: int, user=Depends(get_current_user), session: AsyncSession = Depends(get_db)):
    log = await session.get(CatchLog, log_id)
    if not log or log.user_id != user.id:
        raise HTTPException(404, "记录不存在")
    grant = await session.get(CatchPublication, log_id)
    return {"consent": bool(grant and grant.consent), "approved": bool(grant and grant.reviewer_id)}


@router.put("/{log_id}/publication")
async def authorize_publication(log_id: int, consent: bool, user=Depends(get_current_user), session: AsyncSession = Depends(get_db)):
    log = await session.get(CatchLog, log_id, with_for_update=True)
    if not log or log.user_id != user.id:
        raise HTTPException(404, "记录不存在")
    grant = await session.get(CatchPublication, log_id)
    if not grant:
        grant = CatchPublication(log_id=log_id)
        session.add(grant)
    grant.consent = consent
    if not consent:
        grant.reviewer_id = None
    await session.commit()
    return {"consent": consent}


@router.put("/{log_id}/publication/review")
async def review_publication(log_id: int, approved: bool, version: str | None = None, admin=Depends(require_admin_user), session: AsyncSession = Depends(get_db)):
    log = await session.get(CatchLog, log_id, with_for_update=True)
    grant = await session.get(CatchPublication, log_id)
    if not grant or not grant.consent:
        raise HTTPException(409, "记录作者尚未授权")
    if approved:
        if version != (await sea_catches.review_snapshot(session,log))["version"]:
            raise HTTPException(409,"请重新打开当前鱼获后审核")
    grant.reviewer_id = admin.id if approved else None
    await session.commit()
    return {"approved": approved}
