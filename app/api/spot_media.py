from app.services.public_spots import public_catch_condition, public_conditions
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy import select, cast, Text
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.config import get_db
from app.core.deps import get_optional_user, get_current_user, require_admin_user
from app.models import FishingSpot, CatchLog
from app.models.sea import SpotMedia, FleetReview
from app.services import sea_fleet as fleet
from app.core.config import settings
from app.services.spot_media import ROOT

router = APIRouter(tags=["spot-media"])
Kind = Literal["spots", "logs", "fleet"]


@router.get("/media/{kind}/{key}")
async def display(kind: Kind, key: str, session: AsyncSession = Depends(get_db), user=Depends(get_optional_user)):
    row = await session.get(SpotMedia, key)
    if not row or row.kind != kind:
        raise HTTPException(404)
    privileged = user and (row.owner_id == user.id or user.is_admin)
    if not privileged:
        if not row.consent or not row.approved:
            raise HTTPException(404)
        path = f"/media/{kind}/{key}"
        query = select(FishingSpot.id).where(*public_conditions())
        if kind == "spots":
            query = query.where(FishingSpot.user_id == row.owner_id,
                                ("," + FishingSpot.image_url + ",").contains("," + path + ","))
        elif kind == "fleet":
            if not settings.SEA_PUBLIC_ENABLED:
                raise HTTPException(404)
            query = fleet.query("operators").with_only_columns(fleet.O.id).join(FleetReview,FleetReview.operator_id == fleet.O.id).where(
                FleetReview.photo_key == row.key, FleetReview.approved.is_(True), FleetReview.retired_at.is_(None), FleetReview.expires_at > fleet.now())
        else:
            query = query.join(CatchLog).where(public_catch_condition(), CatchLog.user_id == row.owner_id,
                                               cast(CatchLog.photo_urls, Text).contains('"' + path + '"'))
        if not await session.scalar(query.limit(1)):
            raise HTTPException(404)
    file = ROOT / row.key
    if not file.is_file():
        raise HTTPException(404)
    return FileResponse(file, media_type="image/jpeg", headers={"Cache-Control": "private, no-store", "Vary": "Authorization"})


@router.put("/api/media/{key}/consent")
async def consent(key: str, granted: bool, user=Depends(get_current_user), session: AsyncSession = Depends(get_db)):
    row = await session.get(SpotMedia, key, with_for_update=True)
    if not row or row.owner_id != user.id:
        raise HTTPException(404)
    row.consent = granted
    if not granted:
        row.approved = False
    await session.commit()
    return {"consent": granted}


@router.put("/api/media/{key}/review")
async def review(key: str, approved: bool, admin=Depends(require_admin_user), session: AsyncSession = Depends(get_db)):
    row = await session.get(SpotMedia, key, with_for_update=True)
    if not row:
        raise HTTPException(404)
    if approved and not row.consent:
        raise HTTPException(409, "作者尚未授权公开照片")
    row.approved = approved
    await session.commit()
    return {"approved": approved}
