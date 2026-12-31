import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import httpx
from sqlalchemy import select
import test_sea_foundation as foundation
from app.core.config import get_db, settings
from app.main import app
from app.models import CatchLog, FishingSpot, sea as db
from app.services.sea_discovery import marker_kind


class SeaDiscoveryTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        await foundation.SeaFoundationTest.asyncSetUp(self)
        self.addAsyncCleanup(foundation.SeaFoundationTest.asyncTearDown,self)
        await self.client.aclose()
        app.dependency_overrides[get_db] = self.app.dependency_overrides[get_db]
        self.addCleanup(app.dependency_overrides.pop,get_db)
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url="http://test")
        self.db.add_all([db.SeaArea(id=1,name="海域",code="sea"),db.SeaRegion(id=1,name="海岛地区",code="region",kind="administrative")])
        self.db.flush()
        self.db.add(db.SeaArea(id=2,name="子海域",code="bay",parent_id=1))
        self.db.flush()
        for i in range(11,19):
            self.db.add(FishingSpot(id=i,name="样本"+str(i),user_id=2,water_type="sea",
                latitude=38.987654,longitude=121.123456,catalog_data={"private":"SECRET"},
                fishing_status="confirmed_fishing",fishing_status_source="样本公开依据",publish_status="published",last_verified_at=datetime.utcnow()))
        self.db.flush()
        self.db.add_all([db.SeaSpotProfile(spot_id=i,role="fishing_spot",area_id=2,region_id=1,
               terrain="砂底",depth_min_m=5,depth_max_m=20,history_notes="SECRET") for i in range(11,19)])
        self.db.flush()
        self.db.get(FishingSpot,14).publish_status="pending_review"
        self.db.get(FishingSpot,15).fishing_status="restricted"
        self.db.get(FishingSpot,16).publish_status="archived"
        self.db.get(FishingSpot,17).fishing_status="location_only"
        self.db.add_all([db.SpotMethod(spot_id=11,method="shore"),db.SpotType(spot_id=11,kind="wreck"),
                         db.SpotSpecies(spot_id=11,species_id=1),db.SpotMonth(spot_id=11,month=8)])
        for i in range(11,18):
            self.db.add(db.SpotSource(id=i,spot_id=i,kind="official",title="样例",url="https://example.org"))
        self.db.flush()
        for i in range(11,18):
            self.db.add(db.PublicPosition(spot_id=i,source_id=i,reviewer_id=1,latitude=38.1,longitude=121.9,
                accuracy="area_reference" if i==12 else "point",expires_at=datetime.now(timezone.utc)+timedelta(days=-1 if i==13 else 2)))
        self.db.commit()

    async def fetch(self,path,code=200):
        r = await self.client.get(path)
        self.assertEqual(r.status_code,code,(path,r.text[:240]))
        if path.startswith(("/api/sea","/sea")):
            self.assertIn("no-store",r.headers.get("Cache-Control",""))
        for secret in ("38.987654","121.123456","SECRET"):
            self.assertNotIn(secret,r.text)
        return r

    async def test_filter_paging_and_context(self):
        filters="q=样本&area_id=1&region_id=1&method=shore&species_id=1&month=8&min_depth=10&max_depth=15&kind=wreck&status=confirmed_fishing"
        self.assertEqual([item["id"] for item in (await self.fetch("/api/sea/spots?"+filters)).json()],[11])
        html=(await self.fetch("/sea/spots?"+filters)).text
        self.assertIn("样本11",html)
        self.assertIn("area_id=1&amp;region_id=1",html)
        self.assertNotIn("样本12",html)
        second=(await self.fetch("/api/sea/spots?limit=1&offset=1&region_id=&method=")).json()
        self.assertEqual(second[0]["id"],12)
        self.assertFalse((await self.fetch("/api/sea/spots?q=%25")).json())
        await self.fetch("/sea/map?min_depth=12&max_depth=2",422)
        await self.fetch("/api/sea/spots?month=15",422)

    async def test_regional_species_alias_and_current_review(self):
        self.db.add(db.SpeciesAlias(species_id=1, name="地方名", normalized_name="地方名", region_scope="region", source="SECRET"))
        self.db.get(FishingSpot,11).last_verified_at = None
        self.db.add(db.SpotVerification(spot_id=11, source_id=11, reviewer_id=1, subject="identity",
                    result="verified", notes="SECRET", verified_at=datetime(2025,7,1)))
        self.db.commit()
        for text in ("地方名","测试鱼"):
            self.assertEqual([p["id"] for p in (await self.fetch("/api/sea/spots?q="+text)).json()],[11])
        self.assertIn("2025-07-01",(await self.fetch("/sea/spots/11")).text)
        self.db.get(db.SeaSpotProfile,11).region_id=None
        self.db.commit()
        self.assertEqual((await self.fetch("/api/sea/spots?q=地方名")).json(),[])

    async def test_map_uses_only_current_public_geometry_in_both_modes(self):
        url="/api/sea/map?west=120&east=123&south=37&north=39&zoom="
        data=(await self.fetch(url+"10")).json()
        self.assertEqual([(p["id"],p["kind"],p["accuracy"]) for p in data["items"]],
                         [(11,"wreck","point"),(12,"other","area_reference")])
        self.assertEqual([x["count"] for x in (await self.fetch(url+"4")).json()["items"]],[2])
        self.assertEqual(len((await self.fetch(url+"10&method=shore")).json()["items"]),1)
        self.assertEqual((await self.fetch("/api/sea/map?west=170&east=-170&south=0&north=60&zoom=10")).json()["items"],[])
        await self.fetch("/api/sea/map?west=-181&east=120&south=10&north=25&zoom=10",422)
        await self.fetch("/api/sea/map?west=100&east=120&south=25&north=10&zoom=10",422)
        self.db.delete(self.db.get(db.PublicPosition,11))
        self.db.commit()
        self.assertNotIn(11,[v["id"] for v in (await self.fetch(url+"13")).json()["items"]])
        self.assertIsNone((await self.fetch("/api/spots/11")).json()["latitude"])
        self.assertNotIn("sea-location",(await self.fetch("/sea/spots/11")).text)

    async def test_full_page_routes_permission_and_return(self):
        for path in ("/sea","/sea/spots","/sea/map","/sea/spots/11"):
            self.assertIn("海钓",(await self.fetch(path)).text)
        exact=(await self.fetch("/sea/spots/11")).text
        self.assertIn("已核验点位",exact)
        self.assertIn("沉船区",exact)
        ref=(await self.fetch("/sea/spots/12?origin=map&region_id=1&lat=38&lng=121&z=10")).text
        self.assertIn("区域参考位置",ref)
        self.assertIn("href=\"/sea/map?region_id=1&amp;lat=38.0&amp;lng=121.0&amp;z=10\"",ref)
        self.assertNotIn("查看点位 →",ref)
        for i in (14,15,16):
            await self.fetch("/sea/spots/"+str(i),404)
        with patch.object(settings,"SEA_PUBLIC_ENABLED",False):
            for path in ("/sea","/sea/spots","/sea/map","/sea/spots/11","/api/sea/map","/api/sea/spots/11"):
                await self.fetch(path,404)
            self.assertNotIn('href="/sea"',(await self.fetch("/spots")).text)

    async def test_real_catch_dates_and_service_visibility(self):
        for i,spot,age in [(31,11,0),(32,11,40),(33,14,1),(34,11,-4),(35,11,2)]:
            self.db.add(CatchLog(id=i,spot_id=spot,user_id=2,fishing_at=datetime.utcnow()-timedelta(days=age),
                                 duration=20,quantity=1,species="样例鱼种"+str(i)))
        self.db.flush()
        self.db.add_all([db.CatchPublication(log_id=i,consent=i!=35,reviewer_id=1) for i in range(31,36)])
        self.db.add(db.BoatOperator(id=1,name="主体",operating_status="active",verification_status="pending"))
        self.db.flush()
        self.db.add(db.FishingBoat(id=1,name="船一",operator_id=1,active=True))
        self.db.flush()
        self.db.add(db.CharterService(id=1,name="公开服务样例",boat_id=1,active=True))
        self.db.flush()
        self.db.add(db.SpotServiceRelation(spot_id=11,service_id=1)); self.db.commit()
        html=(await self.fetch("/sea")).text
        self.assertIn("样例鱼种31",html)
        for text in ("样例鱼种32","样例鱼种33","样例鱼种34","样例鱼种35","公开服务样例"):
            self.assertNotIn(text,html)
        self.assertFalse((await self.fetch("/api/sea/spots?has_service=true")).json())
        self.assertIn("样例鱼种32",(await self.fetch("/sea/spots/11")).text)
        self.db.get(db.BoatOperator,1).verification_status="verified"
        self.db.commit()
        # A legacy status alone is insufficient. Fleet reviews are recorded separately.
        self.assertNotIn("公开服务样例",(await self.fetch("/sea/spots/11")).text)
        self.db.get(db.CharterService,1).passengers=3
        self.db.get(db.FishingBoat,1).passenger_capacity=4
        for key in ("operator_id","boat_id","service_id"):
            self.db.add(db.FleetReview(**{key:1},reviewer_id=1,approved=True,evidence="样例",
                        reviewed_at=datetime.now(timezone.utc),expires_at=datetime.now(timezone.utc)+timedelta(days=2)))
        self.db.commit()
        self.assertIn("公开服务样例",(await self.fetch("/sea/spots/11")).text)
        self.assertEqual([v["id"] for v in (await self.fetch("/api/sea/spots?has_service=true")).json()],[11])

    async def test_seed_is_idempotent_and_map_types(self):
        seed=(Path(__file__).resolve().parents[1]/"scripts/seed_sea_directory.sql").read_text()
        initial=len(self.db.scalars(select(FishingSpot.id)).all())
        raw=self.db.connection().connection.driver_connection
        raw.executescript(seed);raw.executescript(seed)
        self.assertEqual(initial,len(self.db.scalars(select(FishingSpot.id)).all()))
        for name in ("渤海湾","黄海","东海","南海","大连长海","天津滨海","沧州黄骅"):
            self.assertIn(name,(await self.fetch("/sea")).text)
        for types,methods,role,expected in [(["nearshore_reef"],[],None,"reef"),([],[],"aquaculture","farm"),
                ([],["boat"],None,"boat"),([],["shore"],None,"shore")]:
            self.assertEqual(marker_kind(types,methods,role),expected)
