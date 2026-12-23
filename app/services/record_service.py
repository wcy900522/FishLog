from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession
from datetime import datetime, timezone
from sqlalchemy import select
from app.core.time import aware_utc, naive_utc
from fastapi import HTTPException
from app.services import sea_catches, fishing_taxonomy as taxonomy
from app.services.spot_media import check_ownership

from app.core.deps import is_admin_user
from app.models import CatchLog, User
from app.repositories import CatchLogRepository, FishingSpotRepository
from app.schemas import CatchLogCreate, CatchLogUpdate
from app.services.badge_service import BadgeService
from app.services.experience_service import ExperienceService
from app.services.weather_service import WeatherService
from app.services.coordinates import verified, unavailable
from app.services.spot_catalog import visible
from app.services.public_spots import safe_location


async def record_weather(spot, user, fishing_at=None):
    now = datetime.now(timezone.utc)
    if fishing_at is not None and abs((now - aware_utc(fishing_at)).total_seconds()) > 3600:
        return {"raw_json": {"status": "not_recorded", "reason": "historical_trip", "message": "未采集该出钓时段的天气"}}
    position = None
    if spot.user_id == user.id or is_admin_user(user):
        if verified(spot):
            position = spot
    else:
        position = safe_location(spot)
    if position:
        data = await WeatherService.get_current_weather(float(position.latitude), float(position.longitude))
        return {**data, "raw_json": {**(data.get("raw_json") or {}), "captured_at": now.isoformat(),
                "fishing_at": aware_utc(fishing_at).isoformat() if fishing_at else None,
                "context": "保存时的天气参考", "source": data.get("source"), "status": data.get("status")}}
    return {"raw_json": {"status": "not_recorded", "reason": "location_unavailable"}}


class RecordService:
    @staticmethod
    async def list_public_records(
        session: AsyncSession,
        spot_id: int | None = None,
        species: str | None = None,
        bait: str | None = None,
        date_from: datetime | None = None,
        date_to: datetime | None = None,
        offset: int = 0, limit: int = 50,
    ) -> list[CatchLog]:
        return await CatchLogRepository.get_all_logs(
            session,
            public_only=True,
            spot_id=spot_id,
            species=species,
            bait=bait,
            date_from=date_from,
            date_to=date_to, offset=offset, limit=limit,
        )

    @staticmethod
    async def list_records(
        session: AsyncSession,
        user: User,
        spot_id: int | None = None,
        species: str | None = None,
        bait: str | None = None,
        date_from: datetime | None = None,
        date_to: datetime | None = None,
        offset: int = 0, limit: int = 50,
    ) -> list[CatchLog]:
        return await CatchLogRepository.get_logs_by_user(
            session,
            user.id,
            spot_id=spot_id,
            species=species,
            bait=bait,
            date_from=date_from,
            date_to=date_to, offset=offset, limit=limit,
        )

    @staticmethod
    async def create_record(session: AsyncSession, user: User, record_data: CatchLogCreate) -> CatchLog:
        if getattr(record_data,"request_key",None):
            existing = await sea_catches.replay(session,user.id,record_data)
            if existing:
                await taxonomy.hydrate(session, "catch_logs", [existing])
                return existing
        else:
            await session.scalar(select(User.id).where(User.id == user.id).with_for_update())
        spot = await FishingSpotRepository.get_spot_by_id(session, record_data.spot_id, lock=True)
        if spot and getattr(spot, "publish_status", None) == "archived":
            raise HTTPException(409, "地点已归档")
        if not visible(spot, user):
            raise ValueError("Spot not found")

        weather = await record_weather(spot, user, record_data.fishing_at)
        await check_ownership(session, getattr(record_data, "photo_urls", None), "logs", user.id)
        record = await CatchLogRepository.create_log(session, user.id, record_data, weather)
        await ExperienceService.award_catch_log(session, user, record, commit=False)
        await BadgeService.unlock_eligible_badges(session, user.id, commit=False)
        await session.commit()
        return record

    @staticmethod
    async def get_record(session: AsyncSession, user: User, record_id: int, *, lock: bool = False) -> CatchLog | None:
        return await CatchLogRepository.get_log_by_id(
            session,
            record_id,
            None if is_admin_user(user) else user.id, lock=lock,
        )

    @staticmethod
    async def update_record(
        session: AsyncSession,
        user: User,
        record_id: int,
        record_data: CatchLogUpdate,
    ) -> CatchLog | None:
        record = await RecordService.get_record(session, user, record_id, lock=True)
        if not record:
            return None

        if getattr(record_data, "consent_to_publish", None) is not None and record.user_id != user.id:
            raise HTTPException(403, "仅作者可授权公开")
        date_changed = record_data.fishing_at is not None and naive_utc(record_data.fishing_at) != record.fishing_at
        next_spot_id = record_data.spot_id or record.spot_id
        spot = await FishingSpotRepository.get_spot_by_id(session, next_spot_id, lock=True)
        if spot and getattr(spot, "publish_status", None) == "archived":
            if next_spot_id != record.spot_id:
                raise HTTPException(409, "地点已归档")
            weather = {"raw_json": {"status": "not_recorded", "reason": "date_changed"}} if date_changed else {}
        else:
            if not visible(spot, user):
                raise ValueError("Spot not found")
            weather = {}
            if next_spot_id != record.spot_id or date_changed:
                weather = await record_weather(spot, user, record_data.fishing_at or record.fishing_at)
        await check_ownership(session, getattr(record_data, "photo_urls", None), "logs", getattr(record, "user_id", user.id))
        return await CatchLogRepository.update_log(session, record, record_data, weather)

    @staticmethod
    async def delete_record(session: AsyncSession, user: User, record_id: int) -> bool:
        record = await RecordService.get_record(session, user, record_id)
        if not record:
            return False
        await CatchLogRepository.delete_log(session, record)
        return True
