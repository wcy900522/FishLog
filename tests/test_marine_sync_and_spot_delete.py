import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import httpx
from fastapi import FastAPI
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.api import review, sea, spots, weather
from app.core.config import Base, get_db
from app.core.deps import get_current_user, get_optional_user
from app.core.request_limits import WindowLimiter
from app.models import FishingSpot, User, sea as sea_models
from app.services.marine_service import MarineService


class _AsyncSessionAdapter:
    def __init__(self, session: Session):
        self.session = session
        self.add = session.add

    def __getattr__(self, name):
        method = getattr(self.session, name)

        async def call(*args, **kwargs):
            return method(*args, **kwargs)

        return call


class MarineSyncAndSpotDeleteTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        rate_scope = patch("app.core.request_limits.limiter", WindowLimiter())
        rate_scope.start()
        self.addCleanup(rate_scope.stop)

        self.engine = create_engine("sqlite://")
        with self.engine.begin() as conn:
            conn.exec_driver_sql("PRAGMA foreign_keys = ON")
            Base.metadata.create_all(conn)
        self.db = Session(self.engine, expire_on_commit=False)
        self.admin = User(id=1, nickname="审核人员", password_hash="fixture", is_admin=True)
        self.owner = User(id=2, nickname="作者", password_hash="fixture")
        self.db.add_all([self.admin, self.owner])
        self.db.commit()

        self.actor = None
        self.app = FastAPI()
        for router in (review.router, weather.router, spots.router, sea.public_router):
            self.app.include_router(router)

        async def database():
            try:
                yield _AsyncSessionAdapter(self.db)
            finally:
                self.db.rollback()

        self.app.dependency_overrides[get_db] = database
        self.app.dependency_overrides[get_current_user] = lambda: self.actor
        self.app.dependency_overrides[get_optional_user] = lambda: self.actor
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=self.app), base_url="http://test")

    async def asyncTearDown(self):
        await self.client.aclose()
        self.db.close()
        self.engine.dispose()

    def test_marine_regions_complete_and_preserve_legacy_ids(self):
        regions = MarineService.regions()
        ids = {row["id"] for row in regions}
        for legacy_id in ("huanghua", "caofeidian", "qinhuangdao", "huludao", "jinzhou", "panjin", "yingkou"):
            self.assertIn(legacy_id, ids)
        for added_id in ("tianjin_binhai", "dalian", "dalian_changhai", "dandong", "qingdao", "zhoushan", "xiamen", "shenzhen", "sanya"):
            self.assertIn(added_id, ids)
        self.assertGreaterEqual(len(regions), 35)
        for row in regions:
            self.assertNotIn("keywords", row)
            self.assertIn("sea_area", row)
            self.assertIn("featured", row)

        self.assertEqual(MarineService.match_region(province="天津", city="天津", name="东疆港")["id"], "tianjin_binhai")
        self.assertEqual(MarineService.match_region(province="山东", city="青岛", name="青岛栈桥海域")["id"], "qingdao")
        self.assertEqual(MarineService.match_region(province="福建", city="厦门", name="厦门五缘湾")["id"], "xiamen")
        self.assertEqual(MarineService.match_region(province="广东", city="深圳", name="大梅沙海滨")["id"], "shenzhen")
        self.assertEqual(MarineService.match_region(province="辽宁省", city="大连市", district="长海县", name="大长山岛")["id"], "dalian_changhai")
        self.assertEqual(MarineService.match_region(province="辽宁省", city="丹东市", district="东港市", name="大鹿岛")["id"], "dandong")

    async def test_marine_spots_sync_and_privacy(self):
        self.db.add(FishingSpot(
            id=101, name="青岛栈桥海域", province="山东", city="青岛", water_type="sea",
            latitude=36.061, longitude=120.319, coordinate_crs="UNKNOWN",
            publish_status="published", fishing_status="unknown",
        ))
        self.db.add(FishingSpot(
            id=102, user_id=self.owner.id, name="我的海钓点", province="广东", city="深圳", water_type="sea",
            latitude=22.58, longitude=114.48, coordinate_crs="WGS84", coordinate_source="manual_wgs84",
            publish_status="pending_review", fishing_status="unknown",
        ))
        self.db.add(FishingSpot(
            id=103, user_id=self.owner.id, name="已删除海钓点", province="福建", city="厦门", water_type="sea",
            publish_status="archived", fishing_status="unknown",
        ))
        self.db.commit()

        self.actor = None
        resp = await self.client.get("/api/weather/marine/spots")
        self.assertEqual(resp.status_code, 200)
        spots_list = resp.json()["spots"]
        self.assertEqual([s["id"] for s in spots_list], [101])
        self.assertEqual(spots_list[0]["fallback_region_id"], "qingdao")
        self.assertIsNone(spots_list[0]["latitude"])
        self.assertNotIn("36.061", resp.text)

        self.actor = self.owner
        resp_owner = await self.client.get("/api/weather/marine/spots")
        self.assertEqual(resp_owner.status_code, 200)
        owner_ids = {s["id"] for s in resp_owner.json()["spots"]}
        self.assertEqual(owner_ids, {101, 102})

    async def test_can_manage_flag_and_delete_syncs_all_lists(self):
        self.db.add(FishingSpot(
            id=201, user_id=self.owner.id, name="用户海钓点", province="天津", city="天津", water_type="sea",
            publish_status="published", fishing_status="confirmed_fishing",
            fishing_status_source="official", last_verified_at=datetime.utcnow(),
        ))
        self.db.add(FishingSpot(
            id=202, catalog_key="cat-sea-1", name="资料库海钓点", province="辽宁省", city="大连市",
            district="长海县", water_type="sea", publish_status="published", fishing_status="unknown",
        ))
        self.db.flush()
        self.db.add(sea_models.SpotSource(id=201, spot_id=201, kind="official", title="依据", url="https://example.org"))
        self.db.flush()
        self.db.add(sea_models.PublicPosition(
            spot_id=201, source_id=201, reviewer_id=self.admin.id, accuracy="point",
            latitude=39.0, longitude=117.9, expires_at=datetime.now(timezone.utc) + timedelta(days=5),
        ))
        self.db.commit()

        self.actor = None
        guest_spots = {s["id"]: s for s in (await self.client.get("/api/spots")).json()}
        self.assertFalse(guest_spots[201]["can_manage"])
        self.assertFalse(guest_spots[202]["can_manage"])

        self.actor = self.owner
        owner_spots = {s["id"]: s for s in (await self.client.get("/api/spots")).json()}
        self.assertTrue(owner_spots[201]["can_manage"])
        self.assertFalse(owner_spots[202]["can_manage"])
        self.assertEqual((await self.client.delete("/api/spots/202")).status_code, 403)

        del_resp = await self.client.delete("/api/spots/201")
        self.assertEqual(del_resp.status_code, 200)
        self.assertTrue(del_resp.json()["archived"])
        self.assertIsNone(self.db.get(sea_models.PublicPosition, 201))
        self.assertNotIn(201, [s["id"] for s in (await self.client.get("/api/spots")).json()])
        self.assertNotIn(201, [s["id"] for s in (await self.client.get("/api/weather/marine/spots")).json()["spots"]])

        self.actor = self.admin
        admin_detail = (await self.client.get("/api/spots/202")).json()
        self.assertTrue(admin_detail["can_manage"])
        admin_del = await self.client.delete("/api/spots/202")
        self.assertEqual(admin_del.status_code, 200)
        self.assertNotIn(202, [s["id"] for s in (await self.client.get("/api/spots")).json()])

    async def test_resolve_location_returns_candidates_and_geocodes_landmarks(self):
        from unittest.mock import AsyncMock
        from app.services.spot_location import resolve_location
        from app.services.tianditu import TiandituProvider

        # Administrative area result (e.g. 北戴河) returns selectable candidate instead of dead-end not_found
        admin_hit = {"status": "ok", "results": [{"name": "北戴河区", "latitude": 39.83, "longitude": 119.48, "address": "", "place_type": "administrative", "needs_click": True, "coordinate_crs": "WGS84", "coordinate_source": "tianditu_search"}]}
        with patch.object(TiandituProvider, "search", AsyncMock(return_value=admin_hit)), \
             patch.object(TiandituProvider, "geocode", AsyncMock(return_value={"status": "empty", "results": []})):
            res = await resolve_location("北戴河")
        self.assertEqual(res["status"], "candidates")
        self.assertEqual(res["results"][0]["name"], "北戴河区")

        # Partial POI hits (e.g. 东疆港) return selectable candidates instead of not_found
        poi_hits = {"status": "ok", "results": [
            {"name": "东疆湾沙滩景区", "latitude": 38.98, "longitude": 117.85, "address": "天津市滨海新区东疆保税港区", "place_type": "place", "needs_click": False, "coordinate_crs": "WGS84", "coordinate_source": "tianditu_search"},
            {"name": "东疆港游艇码头", "latitude": 38.99, "longitude": 117.86, "address": "天津市滨海新区", "place_type": "pier", "needs_click": False, "coordinate_crs": "WGS84", "coordinate_source": "tianditu_search"},
        ]}
        with patch.object(TiandituProvider, "search", AsyncMock(return_value=poi_hits)), \
             patch.object(TiandituProvider, "geocode", AsyncMock(return_value={"status": "empty", "results": []})):
            res = await resolve_location("东疆港")
        self.assertEqual(res["status"], "candidates")
        self.assertEqual(len(res["results"]), 2)

        # High-confidence geocode landmark (e.g. 青岛栈桥) resolves directly
        geo_hit = {"status": "ok", "results": [{"name": "青岛栈桥", "latitude": 36.058, "longitude": 120.315, "address": "", "place_type": "place", "needs_click": False, "coordinate_crs": "WGS84", "coordinate_source": "tianditu_search", "match_score": 100.0, "match_level": "兴趣点"}]}
        rev_hit = {"status": "ok", "province": "山东省", "city": "青岛市", "district": "市南区"}
        with patch.object(TiandituProvider, "search", AsyncMock(return_value={"status": "ok", "results": []})), \
             patch.object(TiandituProvider, "geocode", AsyncMock(return_value=geo_hit)), \
             patch.object(TiandituProvider, "reverse", AsyncMock(return_value=rev_hit)):
            res = await resolve_location("青岛栈桥")
        self.assertEqual(res["status"], "resolved")
        self.assertEqual(res["selected"]["city"], "青岛市")

    @patch('app.core.config.settings.SPOT_QUICK_PUBLISH_ENABLED', False)
    async def test_standard_review_does_not_auto_publish_or_invent_a_source(self):
        self.actor = self.admin
        response = await self.client.post('/api/spots', json={
            'name': '待审核海钓点', 'water_type': 'sea', 'province': '河北省', 'city': '秦皇岛市',
            'latitude': 39.88, 'longitude': 119.58, 'coordinate_crs': 'WGS84',
            'coordinate_source': 'browser_wgs84', 'location_accuracy': 'point', 'publish_immediately': True,
        })
        self.assertEqual(response.status_code, 200, response.text)
        item = response.json()
        self.assertEqual(item['publish_status'], 'pending_review')
        path = f"/api/admin/review/spots/{item['id']}"
        version = (await self.client.get(path)).json()['version']
        rejected = await self.client.put(path+'/decision', json={
            'action':'publish', 'version':version, 'rights_reviewed':True,
        })
        self.assertEqual(rejected.status_code, 422)
        self.assertIsNone(self.db.get(sea_models.PublicPosition, item['id']))

    @patch('app.core.config.settings.SPOT_QUICK_PUBLISH_ENABLED', True)
    async def test_quick_publish_for_admin_and_one_click_review(self):
        # 1. Non-admin cannot bypass review via publish_immediately
        self.actor = self.owner
        payload = {
            "name": "普通用户现场定位海钓点",
            "province": "河北省",
            "city": "秦皇岛市",
            "water_type": "sea",
            "latitude": 39.88,
            "longitude": 119.58,
            "coordinate_crs": "WGS84",
            "coordinate_source": "browser_wgs84",
            "location_accuracy": "point",
            "publish_immediately": True,
        }
        owner_created = (await self.client.post("/api/spots", json=payload)).json()
        self.assertEqual(owner_created["publish_status"], "pending_review")

        # 2. Admin can 1-click approve without manually supplying source URL, expires_at, or fishing_status
        self.actor = self.admin
        detail = (await self.client.get(f"/api/admin/review/spots/{owner_created['id']}")).json()
        decide = await self.client.put(
            f"/api/admin/review/spots/{owner_created['id']}/decision",
            json={
                "version": detail["version"],
                "action": "publish",
                "rights_reviewed": True,
                "map_mode": "grant",
                "position": {"accuracy": "point", "latitude": "39.880000", "longitude": "119.580000"},
            },
        )
        self.assertEqual(decide.status_code, 200, decide.text)
        public_reviewed = (await self.client.get(f"/api/spots/{owner_created['id']}")).json()
        self.assertEqual(public_reviewed["publish_status"], "published")
        self.assertTrue(public_reviewed["direct_navigation"])
        self.assertAlmostEqual(public_reviewed["latitude"], 39.88, places=4)

        # 3. Admin adding a sea spot with publish_immediately=True publishes directly with map coordinates
        admin_created = (await self.client.post("/api/spots", json={**payload, "name": "管理员现场一键海钓点"})).json()
        self.assertEqual(admin_created["publish_status"], "published")
        self.actor = None
        public_direct = (await self.client.get(f"/api/spots/{admin_created['id']}")).json()
        self.assertTrue(public_direct["direct_navigation"])
        self.assertAlmostEqual(public_direct["latitude"], 39.88, places=4)
        marine_ids = [s["id"] for s in (await self.client.get("/api/weather/marine/spots")).json()["spots"]]
        self.assertIn(admin_created["id"], marine_ids)


if __name__ == "__main__":
    unittest.main()
