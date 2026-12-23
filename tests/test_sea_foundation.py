import unittest
from datetime import datetime, timezone, timedelta
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import AsyncMock, patch

import httpx
from fastapi import FastAPI
from PIL import Image
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session
from app.api import review, sea, spots, logs, records, spot_media, species
from app.core.config import Base, get_db, settings
from app.core.deps import get_current_user
from app.core.request_limits import WindowLimiter
from app.models import CatchLog, FishSpecies, FishingSpot, SpotReview, User
from app.models.sea import SeaSpotProfile
from app.services import spot_media as media_service


class Adapter:
    """Run the existing SQLite unit fixture through the async endpoint interface."""
    def __init__(self, session):
        self.session = session
        self.add = session.add

    def __getattr__(self, name):
        method = getattr(self.session, name)
        async def call(*args, **kwargs):
            return method(*args, **kwargs)
        return call


class SeaFoundationTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        # Each fixture owns a fresh database/server identity. Its rate-limit
        # state must likewise be isolated from unrelated test cases.
        rate_scope = patch('app.core.request_limits.limiter', WindowLimiter())
        rate_scope.start()
        self.addCleanup(rate_scope.stop)
        self.engine = create_engine("sqlite://")
        with self.engine.begin() as conn:
            conn.exec_driver_sql("PRAGMA foreign_keys = ON")
            Base.metadata.create_all(conn)
        self.db = Session(self.engine, expire_on_commit=False)
        self.admin = User(id=1, nickname="审核人员", password_hash="fixture", is_admin=True)
        self.owner = User(id=2, nickname="作者", password_hash="fixture")
        self.db.add_all([self.admin, self.owner, FishSpecies(id=1, name="测试鱼")])
        self.db.commit()
        self.spot = FishingSpot(id=10, name="湖泊样本", user_id=2, water_type="lake",
            latitude=38.987654, longitude=121.123456, coordinate_crs="WGS84",
            catalog_data={"coordinate_accuracy":"point", "public_contact":"PRIVATE-DATA"})
        self.db.add(self.spot)
        self.db.flush()
        self.db.add(CatchLog(id=20, spot_id=10,user_id=2,fishing_at=datetime.now(timezone.utc).replace(tzinfo=None),duration=90,
                             note="PRIVATE-DATA",weather_snapshot={"private":"PRIVATE-DATA"}))
        self.db.commit()
        self.actor = self.admin
        self.app = FastAPI()
        for router in (review.router, sea.router, sea.public_router, spots.router, logs.router, records.router, spot_media.router, species.router):
            self.app.include_router(router)

        async def database():
            try:
                yield Adapter(self.db)
            finally:
                self.db.rollback()
                self.db.expunge_all()

        async def actor():
            return self.db.get(User, self.actor.id)
        # Store plain identity values, independent of fixture transaction boundaries.
        from types import SimpleNamespace
        def identity(user):
            return SimpleNamespace(id=user.id,nickname=user.nickname,phone=None,is_admin=user.is_admin)
        self.admin, self.owner = identity(self.admin), identity(self.owner)
        self.actor = self.admin
        self.app.dependency_overrides.update({get_db:database,get_current_user:actor})
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=self.app),base_url="http://test")
        for name in ("SEA_ADMIN_ENABLED","SEA_PUBLIC_ENABLED"):
            switch = patch.object(settings, name, True)
            switch.start()
            self.addCleanup(switch.stop)

    async def asyncTearDown(self):
        await self.client.aclose()
        self.db.close()
        self.engine.dispose()

    async def request(self, method, path, data=None, code=200):
        result = await self.client.request(method,path,json=data)
        self.assertEqual(result.status_code,code,result.text)
        return result.json()

    async def post(self, path, data, code=200):
        return await self.request("POST","/api/admin/sea/"+path,data,code)

    async def test_member_submits_pending_sea_spot(self):
        self.actor = self.owner
        payload = {
            "name": "海钓提交测试", "target_species": "海鲈、鲻鱼", "latitude": 39.9, "longitude": 119.6,
            "coordinate_crs": "WGS84", "coordinate_source": "tianditu_map", "location_accuracy": "point",
        }
        saved = await self.request("POST", "/api/spots", dict(payload, water_type="sea"))
        spot_id = saved["id"]
        spot = self.db.get(FishingSpot, spot_id)
        profile = self.db.get(SeaSpotProfile, spot_id)
        self.assertEqual((spot.user_id, spot.publish_status, spot.water_environment, profile.role),
                         (self.owner.id, "pending_review", "saltwater", "fishing_spot"))
        brackish = await self.request("POST", "/api/spots", dict(payload, name="河口新钓点", water_type="brackish"))
        self.assertEqual(self.db.get(SeaSpotProfile, brackish["id"]).role, "fishing_spot")
        self.assertEqual(self.db.get(FishingSpot, brackish["id"]).water_environment, "brackish")
        edit_data = await self.request("GET", f"/api/spots/{brackish['id']}/edit")
        self.assertEqual(edit_data["target_species"], "海鲈、鲻鱼")
        self.assertEqual(await self.request("GET", "/api/sea/spots"), [])
        await self.request("PUT", f"/api/spots/{spot_id}", dict(payload, water_type="lake"), 422)
        await self.request("PUT", f"/api/spots/{spot_id}", dict(payload, water_type="brackish"))
        self.assertEqual(self.db.get(FishingSpot, spot_id).water_environment, "brackish")
        ordinary_spot = await self.request("POST", "/api/spots", dict(payload, name="通用钓点测试", water_type="lake"))
        self.assertIsNone(self.db.get(SeaSpotProfile, ordinary_spot["id"]))
        self.assertEqual(self.db.get(FishingSpot, ordinary_spot["id"]).water_environment, "freshwater")

        reviewed = self.db.get(FishingSpot, spot_id)
        reviewed.publish_status = "published"
        reviewed.water_type = "other"  # Historic records may use the older generic code.
        self.db.commit()
        discovery = await self.request("GET", "/api/sea/spots?q=鲻鱼")
        self.assertEqual([(row["id"], row["target_species"]) for row in discovery], [(spot_id, "海鲈、鲻鱼")])
        filtered = await self.request("GET", "/api/spots?water_type=brackish")
        self.assertEqual([(row["id"], row["water_type"]) for row in filtered], [(spot_id, "brackish")])

    async def test_candidates_classification_species_and_atomicity(self):
        area = await self.post("areas",{"code":"sample","name":"采样海域"})
        region = await self.post("regions",{"code":"island","kind":"island","name":"岛屿样本","area_ids":[area["id"]]})
        profile = {"role":"island","area_id":area["id"],"island_id":region["id"],"water_environment":"brackish",
                   "methods":["shore","lure"],"types":["estuary","nearshore_reef"],"months":[1,12],"species_ids":[1],
                   "depth_min_m":0,"depth_max_m":15.5,"tide_conditions":"平潮","equipment":"样本"}
        created = await self.post("spots",{"name":"待审核区域","profile":profile})
        spot_id = created["spot_id"]
        saved = await self.request("GET",f"/api/admin/sea/spots/{spot_id}/profile")
        self.assertEqual(saved["months"],[1,12])
        self.assertEqual(saved["species_ids"],[1])
        self.assertEqual(saved["water_environment"],"brackish")
        self.assertIsNone(self.db.get(FishingSpot,spot_id).latitude)
        self.assertEqual(await self.request("GET","/api/sea/spots"),[])
        await self.request("GET",f"/api/spots/{spot_id}",code=404)
        await self.post("spots",{"name":"拒绝","profile":dict(profile,months=[13])},422)
        await self.post("spots",{"name":"拒绝","profile":dict(profile,depth_min_m=20)},422)
        await self.post("spots",{"name":"拒绝","profile":dict(profile,species_ids=[999])},409)
        self.assertEqual(self.db.scalar(select(func.count()).select_from(FishingSpot)),2)
        alias = {"name":"地方名","source":"审核来源","region_scope":"island","species_id":1}
        first = await self.post("species-aliases",alias)
        self.assertEqual((await self.post("species-aliases",alias))["id"],first["id"])
        await self.request("DELETE","/api/species/1",code=409)
        source = await self.post(f"spots/{spot_id}/sources",{"kind":"official","title":"样本","url":"https://example.org/record"})
        obs = {"source_id":source["id"],"salinity_value":0,"salinity_unit":"PSU","salinity_observed_at":"2025-01-01T00:00:00Z"}
        await self.post(f"spots/{spot_id}/observations",obs)
        await self.post("spots/10/observations",obs,422)
        self.assertIsNone(self.db.get(FishingSpot,10).water_environment)
        self.assertEqual((await self.request("GET","/api/spots?water_type=lake"))[0]["id"],10)
        self.assertEqual(await self.request("GET","/api/spots?water_environment=freshwater"),[])

    async def test_boats_services_rates_and_archive(self):
        ids = [(await self.post("spots",{"name":name,"profile":{"role":"fishing_spot"}}))["spot_id"] for name in ("甲地","乙地")]
        operators = [(await self.post("operators",{"name":name}))["id"] for name in ("甲主体","乙主体")]
        boats = []
        for operator in (operators[0],operators[0],operators[1]):
            boats.append((await self.post("boats",{"name":"船舶样本","operator_id":operator,"active":True,
                                                  "passenger_capacity":4,"safety_equipment":"救生衣"}))["id"])
        payload = {"name":"服务样本","boat_id":boats[0],"spot_ids":ids+ids,"active":True,"passengers":3}
        a = await self.post("services",payload)
        self.assertEqual(a["spot_ids"],ids)
        b = await self.post("services",dict(payload,boat_id=boats[-1],spot_ids=ids[:1]))
        await self.post("services",dict(payload,passengers=5),422)
        rate = dict(kind="shared",currency="CNY",unit="person",amount=1,starts_on="2025-01-01",ends_on="2025-01-31",source="测试依据")
        await self.post(f"services/{a['id']}/rates",rate)
        await self.post(f"services/{a['id']}/rates",rate,409)
        await self.post(f"services/{a['id']}/rates",dict(rate,kind="whole_boat",unit="boat"))
        await self.request("DELETE",f"/api/admin/sea/boats/{boats[0]}")
        self.assertFalse((await self.request("GET",f"/api/admin/sea/services/{a['id']}"))["active"])
        self.assertTrue((await self.request("GET",f"/api/admin/sea/services/{b['id']}"))["active"])
        await self.request("DELETE",f"/api/admin/sea/operators/{operators[0]}")
        self.assertEqual(self.db.get(FishingSpot,ids[0]).id,ids[0])

    async def test_old_and_new_privacy_routes_and_revocation(self):
        base = "/api/admin/sea/spots/10"
        await self.post("spots/10/profile",{"role":"fishing_spot"})
        src = await self.post("spots/10/sources",{"kind":"official","title":"依据","url":"https://example.org/record"})
        ref = dict(source_id=src["id"],accuracy="area_reference",latitude=38,longitude=121,
                   expires_at=(datetime.now(timezone.utc)+timedelta(days=2)).isoformat())
        await self.request("PUT",base+"/public-position",ref)
        for path in ["/api/spots/10","/api/sea/spots/10"]:
            data = await self.request("GET",path)
            self.assertIsNone(data["latitude"])
            self.assertEqual(data["area_reference"]["latitude"],38)
            self.assertFalse(data["direct_navigation"])
            self.assertNotIn("PRIVATE-DATA",str(data))
        self.assertEqual(await self.request("GET","/api/logs/public"),[])
        self.actor=self.owner
        await self.request("PUT","/api/logs/20/publication?consent=true")
        self.actor=self.admin
        review = await self.request("GET", "/api/admin/review/catches/20")
        await self.request("PUT", "/api/logs/20/publication/review?approved=true&version=" + review["version"])
        for path in ["/api/logs/public","/api/spots/10/catch-logs","/api/sea/catches"]:
            rows=await self.request("GET",path)
            self.assertEqual(rows[0]["id"],20)
            self.assertNotIn("PRIVATE-DATA",str(rows))
        with patch("app.api.spots.WeatherService.get_current_weather",AsyncMock(return_value={
                "temperature":10,"hourly":[{"time":1,"longitude":121.123456}],"raw_json":{"private":"PRIVATE-DATA"}})) as forecast:
            data = await self.request("GET","/api/spots/10/weather")
            forecast.assert_awaited_once_with(38.0,121.0,precise=False)
            self.assertEqual(data["hourly"],[{"time":1}])
            self.assertNotIn("raw_json",data)
        await self.request("PUT",base+"/public-position",dict(ref,accuracy="point"),422)
        await self.request("DELETE",base+"/public-position")
        with patch.object(settings,"SEA_PUBLIC_ENABLED",False):
            await self.request("GET","/api/sea/spots",code=404)
            self.assertIsNone((await self.request("GET","/api/spots/10"))["area_reference"])
        self.assertEqual((await self.request("GET","/api/spots/10/weather"))["status"],"unavailable")
        await self.post("spots/10/verifications",dict(source_id=src["id"],subject="access",result="restricted",notes="核验"))
        self.assertEqual(await self.request("GET","/api/logs/public"),[])
        await self.request("GET","/api/spots/10",code=404)

    async def test_archive_permissions_and_history_on_both_record_routes(self):
        self.actor=self.owner
        await self.request("GET","/api/admin/sea/areas",code=403)
        self.app.dependency_overrides.pop(get_current_user)
        await self.request("GET","/api/admin/sea/areas",code=401)
        self.app.dependency_overrides[get_current_user]=lambda:self.owner
        for _ in range(2):
            await self.request("DELETE","/api/spots/10")
        self.assertEqual(self.db.scalar(select(func.count()).select_from(SpotReview)),1)
        for route in ("logs","records"):
            await self.request("POST","/api/"+route,{"spot_id":10,"fishing_at":"2025-01-01T10:00:00Z","duration":5},409)
            history=await self.request("PUT",f"/api/{route}/20",{"note":"保留历史"})
            self.assertEqual(history["spot_id"],10)
            self.assertEqual(history["weather_snapshot"],{"private":"PRIVATE-DATA"})
        self.assertEqual(await self.request("GET","/api/logs/public"),[])
        self.assertEqual((await self.request("GET","/api/records/20"))["spot_id"],10)

    async def test_private_media_and_revocation(self):
        image=Image.new("RGB",(5,5))
        exif=Image.Exif()
        exif[270]="PRIVATE-DATA"
        stream=BytesIO()
        image.save(stream,format="JPEG",exif=exif)
        with TemporaryDirectory() as directory, patch.object(media_service,"ROOT",Path(directory)), patch.object(spot_media,"ROOT",Path(directory)):
            self.actor=self.owner
            upload=await self.client.post("/api/spots/image",files={"image":("a.jpg",stream.getvalue(),"image/jpeg")},data={"consent":"true"})
            self.assertEqual(upload.status_code,200,upload.text)
            url=upload.json()["url"]
            spot=self.db.get(FishingSpot,10)
            spot.image_url=url
            self.db.commit()
            self.assertEqual((await self.client.get(url)).status_code,404)
            self.actor=self.admin
            await self.request("PUT","/api/media/"+url.split("/")[-1]+"/review?approved=true")
            photo=await self.client.get(url)
            self.assertEqual(photo.status_code,200)
            self.assertFalse(Image.open(BytesIO(photo.content)).getexif())
            self.assertEqual((await self.request("GET","/api/spots/10"))["image_url"],url)
            self.actor=self.owner
            await self.request("PUT","/api/media/"+url.split("/")[-1]+"/consent?granted=false")
            self.assertEqual((await self.client.get(url)).status_code,404)
            self.assertIsNone((await self.request("GET","/api/spots/10"))["image_url"])

    async def test_freshwater_crud_through_existing_routes(self):
        self.actor=self.owner
        payload={"name":"淡水单测样本","city":"样本市","water_type":"river","latitude":30,
                 "longitude":110,"coordinate_crs":"WGS84","coordinate_source":"manual_wgs84"}
        created=await self.request("POST","/api/spots",payload)
        key=created["id"]
        self.assertEqual(created["publish_status"],"pending_review")
        mine=await self.request("GET","/api/spots/mine")
        self.assertIn(key,[s["id"] for s in mine])
        self.assertEqual((await self.request("GET",f"/api/spots/{key}/edit"))["latitude"],30)
        changed=await self.request("PUT",f"/api/spots/{key}",dict(payload,name="更新钓点"))
        self.assertEqual(changed["name"],"更新钓点")
        self.assertEqual(self.db.get(FishingSpot,key).water_environment,"freshwater")
        for _ in range(2):
            await self.request("DELETE",f"/api/spots/{key}")
        self.assertEqual(self.db.get(FishingSpot,key).publish_status,"archived")

    async def test_private_geometry_then_verified_public_point(self):
        row=await self.post("spots",{"name":"坐标单测样本","profile":{"role":"fishing_spot"}})
        key=row["spot_id"]
        source=await self.post(f"spots/{key}/sources",{"kind":"official","title":"受控依据","url":"https://example.org/test"})
        pos={"source_id":source["id"],"latitude":38.1,"longitude":120.1}
        await self.request("PUT",f"/api/admin/sea/spots/{key}/private-position",dict(pos,coordinate_crs="WGS84"))
        spot=self.db.get(FishingSpot,key)
        self.assertIsNone(spot.latitude)
        spot.publish_status="published"
        spot.fishing_status="confirmed_fishing"
        self.db.commit()
        grant=dict(pos,accuracy="point",expires_at=(datetime.now(timezone.utc)+timedelta(days=7)).isoformat())
        await self.request("PUT",f"/api/admin/sea/spots/{key}/public-position",grant,422)
        for subject in ("position","access"):
            await self.post(f"spots/{key}/verifications",{"source_id":source["id"],"subject":subject,
                            "result":"verified","notes":"受控点级资料"})
        await self.request("PUT",f"/api/admin/review/spots/{key}/access",{
            "fishing_status":"confirmed_fishing","reason":"核实作钓准入"})
        await self.request("PUT",f"/api/admin/sea/spots/{key}/public-position",grant)
        detail=await self.request("GET",f"/api/spots/{key}")
        self.assertTrue(detail["direct_navigation"])
        self.assertEqual(detail["latitude"],38.1)
        await self.post(f"spots/{key}/verifications",{"source_id":source["id"],"subject":"position","result":"historical","notes":"资料过期"})
        self.assertIsNone((await self.request("GET",f"/api/sea/spots/{key}"))["latitude"])
