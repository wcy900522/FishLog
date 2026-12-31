import unittest
from datetime import datetime, timedelta, timezone
from uuid import uuid4
from unittest.mock import patch, AsyncMock
import httpx
from sqlalchemy import select, func
import test_sea_foundation as foundation
from app.core.config import get_db, settings
from app.core.deps import get_current_user
from app.main import app
from app.models import CatchLog, FishSpecies, FishingSpot, XPLog, sea as db
from app.services import sea_catches, BadgeService


class CatchTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        await foundation.SeaFoundationTest.asyncSetUp(self)
        self.addAsyncCleanup(foundation.SeaFoundationTest.asyncTearDown, self)
        for dep in (get_db, get_current_user):
            app.dependency_overrides[dep] = self.app.dependency_overrides[dep]
            self.addCleanup(app.dependency_overrides.pop, dep)
        await self.client.aclose()
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
        self.db.add(db.SeaRegion(id=1, code="reg", name="样例地区", kind="administrative"))
        self.db.add(FishSpecies(id=2, name="第二种"))
        self.db.add(FishingSpot(id=11, name="海域样例", water_type="sea",
                                fishing_status="confirmed_fishing", fishing_status_source="样本公开依据",
                                last_verified_at=datetime.utcnow()))
        self.db.flush()
        self.db.add(db.SeaSpotProfile(spot_id=11, role="fishing_spot", region_id=1))
        self.db.commit()
        self.actor = self.owner
        self.body = dict(spot_id=11, duration=60, fishing_at=(datetime.now(timezone.utc)-timedelta(days=1)).isoformat(),
                         species="原记鱼名", quantity=2, weight=1.5, tide="涨潮", consent_to_publish=True, note="PRIVATE-NOTE",
                         sea_profile=dict(method="boat", depth_m=0, lure="假饵样例", rig="钓组样例",
                                          tide_source="observed", species_ids=[2, 1, 2]),
                         request_key=str(uuid4()))

    async def req(self, method, path, data=None, code=200):
        r = await self.client.request(method, path, json=data)
        self.assertEqual(r.status_code, code, (path, r.status_code, r.text[:250]))
        return r

    async def create(self, **changes):
        return (await self.req("POST", "/api/logs", dict(self.body, **changes))).json()["id"]

    async def review(self, key):
        self.actor = self.admin
        doc = (await self.req("GET", "/api/admin/sea/catches/"+str(key))).json()
        await self.req("PUT", f"/api/logs/{key}/publication/review?approved=true&version="+doc["version"])
        self.actor = self.owner
        return doc

    async def test_one_trip_both_write_aliases_rewards_atomic_and_retry(self):
        key = await self.create()
        retry = await self.req("POST", "/api/records", self.body)
        self.assertEqual(retry.json()["id"], key)
        await self.req("POST", "/api/records", dict(self.body, weight=5), 409)
        self.assertEqual(self.db.scalar(select(func.count()).select_from(
            CatchLog).where(CatchLog.spot_id == 11)), 1)
        self.assertEqual(self.db.scalar(select(func.count()).select_from(
            XPLog).where(XPLog.target_id == key, XPLog.reason == "catch_log")), 1)
        for wrong in (dict(spot_id=10), dict(sea_profile={"species_ids": [999]})):
            await self.req("POST", "/api/logs", dict(self.body, **wrong, request_key=str(uuid4())), 422)
        with patch.object(BadgeService, "unlock_eligible_badges", new=AsyncMock(side_effect=RuntimeError("fixture"))):
            with self.assertRaises(Exception):
                await self.req("POST", "/api/logs", dict(self.body, request_key=str(uuid4())))
        self.assertEqual(self.db.scalar(select(func.count()).select_from(db.SeaCatchSubmission)), 1)
        self.assertEqual(self.db.scalar(select(func.count()).select_from(
            CatchLog).where(CatchLog.spot_id == 11)), 1)
        state = (await self.req("GET", f"/api/sea/catch-editor/11?log_id={key}")).json()
        self.assertEqual([i["id"] for i in state["profile"]["species"]], [1, 2])
        self.assertEqual((await self.req("GET", "/api/sea/records")).json()["items"][0]["id"], key)

    async def test_review_rechecks_every_view_and_keeps_photo_grants_separate(self):
        media_key = "a"*32
        self.db.add(db.SpotMedia(key=media_key, approved=False, consent=True, kind="logs", owner_id=2))
        self.db.commit()
        key = await self.create(photo_urls=["/media/logs/"+media_key])
        self.assertEqual((await self.req("GET", "/api/sea/catches")).json(), [])
        self.actor = self.admin
        stale = (await self.req("GET", f"/api/admin/sea/catches/{key}")).json()
        self.assertFalse(stale["photos"][0]["approved"])
        self.actor = self.owner
        await self.req("PUT", f"/api/records/{key}", dict(sea_profile={"method": "rock", "species_ids": [1, 2]}))
        self.actor = self.admin
        await self.req("PUT", f"/api/logs/{key}/publication/review?approved=true&version="+stale["version"], code=409)
        await self.req("PUT", f"/api/media/{media_key}/review?approved=true")
        await self.review(key)
        paths = ["/api/sea/catches", "/api/sea/spots/11/catches", "/api/spots/11/catch-logs",
                 "/api/logs/public", "/sea/catches", "/sea/spots/11", "/sea"]
        for path in paths:
            r = await self.req("GET", path)
            self.assertIn("原记鱼名", r.text, path)
            self.assertNotIn("PRIVATE-NOTE", r.text)
            self.assertIn("no-store", r.headers["Cache-Control"])
        await self.req("PUT", f"/api/media/{media_key}/consent?granted=false")
        self.assertEqual((await self.req("GET", paths[0])).json()[0]["photo_urls"], [])
        await self.req("PUT", f"/api/logs/{key}/publication?consent=false")
        for path in paths:
            self.assertNotIn("原记鱼名", (await self.req("GET", path)).text, path)

    async def test_dates_and_mixed_species_do_not_duplicate_totals(self):
        key = await self.create(fishing_at="2025-01-01T16:05:00Z")
        await self.review(key)
        old = await self.create(request_key=str(uuid4()), fishing_at="2025-01-01T15:59:00Z", species="旧日鱼获", quantity=0, weight=0)
        await self.review(old)
        future = await self.create(request_key=str(uuid4()), fishing_at=(datetime.now(timezone.utc)+timedelta(days=2)).isoformat(), species="未来样例")
        await self.review(future)
        page = await self.req("GET", "/sea/catches?date_from=2025-01-02&date_to=2025-01-02")
        self.assertIn("共 1 次出钓", page.text)
        self.assertIn("已记 1.50 kg", page.text)
        self.assertNotIn("旧日鱼获", page.text)
        self.assertNotIn("原记鱼名", (await self.req("GET", "/sea/catches")).text)
        items = (await self.req("GET", "/api/sea/catches?species_id=2&region_id=1&date_from=2025-01-02")).json()
        self.assertEqual([r["id"] for r in items], [key])
        self.assertEqual(items[0]["fishing_date"], "2025-01-02")
        for path in ("/sea", "/sea/catches", "/sea/spots/11", "/api/sea/catches", "/api/logs/public", "/api/spots/11/catch-logs"):
            self.assertNotIn("未来样例", (await self.req("GET", path)).text)
        await self.req("GET", "/api/sea/catches?date_from=2025-02-12&date_to=2025-02-01", code=422)

    async def test_archive_move_flags_and_author_boundaries(self):
        key = await self.create()
        await self.review(key)
        self.actor = self.admin
        self.assertEqual((await self.req("GET", "/api/sea/records")).json()["items"], [])
        await self.req("GET", f"/api/sea/records/{key}/photos", code=404)
        self.actor = self.owner
        await self.req("GET", f"/api/admin/sea/catches/{key}", code=403)
        self.db.get(FishingSpot, 11).publish_status = "archived"
        self.db.commit()
        await self.req("PUT", f"/api/logs/{key}", {"note": "保留历史"})
        self.assertEqual((await self.req("GET", "/api/sea/records")).json()["items"][0]["publish_status"], "archived")
        await self.req("POST", "/api/records", dict(self.body, request_key=str(uuid4())), 409)
        await self.req("GET", "/api/sea/spots/11/catches", code=404)
        await self.req("PUT", f"/api/records/{key}", dict(spot_id=10))
        self.assertIsNone(self.db.get(db.SeaCatchProfile, key))
        self.assertEqual(self.db.get(CatchLog, key).spot_id, 10)
        self.assertIsNotNone(self.db.get(CatchLog, 20))
        with patch.object(settings, "SEA_PUBLIC_ENABLED", False):
            await self.req("GET", "/sea/catches", code=404)
            await self.req("GET", "/api/sea/records", code=404)
            await self.req("GET", "/api/logs/20")
            self.assertNotIn("PRIVATE-NOTE", (await self.req("GET", "/api/logs/public")).text)
