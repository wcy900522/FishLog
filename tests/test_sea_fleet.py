import unittest
from datetime import timedelta
from unittest.mock import patch
from tempfile import TemporaryDirectory
from pathlib import Path
import httpx
import test_sea_foundation as foundation
from app.core.config import settings, get_db
from app.core.deps import get_current_user
from app.main import app
from app.models import Comment, FishingSpot, Post, sea as db
from app.services import sea_fleet as fleet

ADMIN = "/api/admin/sea/"
PUBLIC = "/api/sea/"


class FleetTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        await foundation.SeaFoundationTest.asyncSetUp(self)
        self.addAsyncCleanup(foundation.SeaFoundationTest.asyncTearDown, self)
        for dep in (get_db, get_current_user):
            app.dependency_overrides[dep] = self.app.dependency_overrides[dep]
            self.addCleanup(app.dependency_overrides.pop, dep)
        await self.client.aclose()
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
        self.now = fleet.now()
        self.future = (self.now+timedelta(days=10)).isoformat()
        self.db.add(db.SeaRegion(id=1, name="沿海样本", kind="administrative", code="fixture"))
        self.db.add(FishingSpot(id=11, name="乙地点", publish_status="published"))
        self.db.flush()
        self.db.add_all([db.SeaSpotProfile(spot_id=i, role="fishing_spot") for i in (10, 11)])
        self.db.commit()
        await self.write("operators", dict(name="甲船长", operating_status="active", region_id=1))
        await self.write("boats", dict(name="甲船", operator_id=1, passenger_capacity=5, active=True, registration_notes="PRIVATE-MATERIAL"))
        self.service = dict(name="甲行程", boat_id=1, active=True, passengers=3, spot_ids=[10, 11], region_id=1)
        await self.write("services", self.service)

    async def req(self, method, url, body=None, code=200):
        resp = await self.client.request(method, url, json=body)
        self.assertEqual(resp.status_code, code, (url, resp.text[:400]))
        if url.startswith((PUBLIC, "/sea/")):
            self.assertIn("no-store", resp.headers["Cache-Control"])
            for private in ("PRIVATE-MATERIAL", "PRIVATE-EVIDENCE"):
                self.assertNotIn(private, resp.text)
        return resp

    async def write(self, path, data, code=200):
        return (await self.req("POST", ADMIN+path, data, code)).json()

    async def publish(self, kind, key=1, **extra):
        route = "fleet/"+kind+"/"+str(key)+"/review"
        state = (await self.req("GET", ADMIN+route)).json()
        body = dict(approved=True, evidence="PRIVATE-EVIDENCE",
                    expires_at=self.future, version=state["version"])
        await self.write(route, dict(body, **extra))
        return body

    async def publish_all(self):
        for kind in ("operators", "boats", "services"):
            await self.publish(kind)

    async def test_hierarchy_and_signed_review(self):
        self.assertEqual((await self.req("GET", PUBLIC+"operators")).json()["items"], [])
        old = await self.publish("operators")
        await self.write("fleet/operators/1/review", old, 409)
        await self.publish("boats")
        await self.req("GET", "/sea/services/1", code=404)
        await self.publish("services")
        for kind in ("operators", "boats", "services"):
            for prefix in (PUBLIC, "/sea/"):
                await self.req("GET", prefix+kind)
                await self.req("GET", prefix+kind+"/1")
            self.assertEqual(len((await self.req("GET", PUBLIC+kind+"?region_id=1&q=甲")).json()["items"]), 1)
        await self.req("GET", PUBLIC+"operators?region_id=0", code=422)
        result = (await self.req("GET", PUBLIC+"services/1")).json()
        self.assertEqual([r["id"] for r in result["spots"]], [10, 11])
        self.assertEqual(result["boat_name"], "甲船")
        self.assertIn('/sea/services/1', (await self.req("GET", "/sea/spots/10")).text)
        await self.req("PUT", ADMIN+"services/1", dict(self.service, name="新行程"))
        await self.req("GET", PUBLIC+"services/1", code=404)
        self.assertNotIn("新行程", (await self.req("GET", "/sea")).text)
        await self.publish("services")
        await self.req("DELETE", ADMIN+"boats/1")
        await self.req("GET", "/sea/services/1", code=404)
        self.assertEqual((await self.req("GET", PUBLIC+"operators/1")).json()["boats"], [])

    async def test_two_operators_multiple_spots_private_links_and_pagination(self):
        await self.publish_all()
        await self.write("operators", dict(name="乙船长", operating_status="active"))
        await self.write("boats", dict(name="乙船", operator_id=2, passenger_capacity=5, active=True))
        await self.write("services", dict(self.service, name="乙行程", boat_id=2))
        for kind in ("operators", "boats", "services"):
            await self.publish(kind, 2)
        await self.write("boats", dict(name="三号船", operator_id=1, passenger_capacity=3, active=True))
        await self.publish("boats", 3)
        result = (await self.req("GET", PUBLIC+"spots/10")).json()
        self.assertEqual({v["id"] for v in result["services"]}, {1, 2})
        self.assertEqual(len((await self.req("GET", PUBLIC+"operators/1")).json()["boats"]), 2)
        for key in (1, 2):
            self.assertEqual(len((await self.req("GET", PUBLIC+"operators/"+str(key))).json()["spots"]), 2)
        first = (await self.req("GET", PUBLIC+"operators?limit=1")).json()
        self.assertTrue(first["has_more"])
        self.assertEqual((await self.req("GET", PUBLIC+"operators?limit=1&offset=1")).json()["items"][0]["id"], 2)
        self.db.get(FishingSpot, 11).fishing_status = "restricted"
        self.db.commit()
        self.assertNotIn("乙地点", (await self.req("GET", "/sea/operators/2")).text)
        await self.req("DELETE", ADMIN+"operators/1")
        await self.req("GET", "/sea/services/1", code=404)
        await self.req("GET", "/sea/services/2")

    async def test_quotes_have_independent_scope_review_expiry_and_revocation(self):
        await self.publish_all()
        today = self.now.astimezone(fleet.ZoneInfo("Asia/Shanghai")).date()
        rate = dict(kind="shared", currency="CNY", unit="person", amount=100, source="PRIVATE-EVIDENCE",
                    starts_on=today.isoformat(), ends_on=today.isoformat())
        await self.write("services/1/rates", rate)
        await self.write("services/1/rates", rate, 409)
        await self.write("services/1/rates", dict(rate, kind="whole_boat", unit="boat", amount=700))
        expired = (today-timedelta(days=1)).isoformat()
        await self.write("services/1/rates", dict(rate, starts_on=expired, ends_on=expired))
        tomorrow = (today+timedelta(days=1)).isoformat()
        await self.write("services/1/rates", dict(rate, starts_on=tomorrow, ends_on=tomorrow))
        self.assertEqual((await self.req("GET", PUBLIC+"services/1")).json()["rates"], [])
        for key in range(1, 5):
            await self.publish("rates", key)
        for kind in ("operators", "boats", "services"):
            rates = (await self.req("GET", PUBLIC+kind+"/1")).json()["rates"]
            self.assertEqual({r["id"] for r in rates}, {1, 2})
            self.assertTrue(all("verified_at" in r and r["service_name"] == "甲行程" for r in rates))
        await self.publish("rates", 2, approved=False)
        self.assertEqual(len((await self.req("GET", PUBLIC+"services/1")).json()["rates"]), 1)
        replacement = await self.write("services/1/rates", dict(rate, kind="whole_boat", unit="boat", amount=650))
        await self.publish("rates", replacement["id"])
        oldstate = (await self.req("GET", ADMIN+"fleet/rates/2/review")).json()
        await self.write("fleet/rates/2/review", dict(version=oldstate["version"], approved=True,
                         evidence="PRIVATE-EVIDENCE", expires_at=self.future), 409)
        self.db.query(db.FleetReview).filter_by(
            operator_id=1).one().expires_at = self.now-timedelta(seconds=2)
        self.db.commit()
        await self.req("GET", PUBLIC+"services/1", code=404)
        self.assertEqual((await self.req("GET", PUBLIC+"spots/10")).json()["services"], [])

    async def test_contact_purpose_time_flags_and_auth(self):
        await self.publish_all()
        grant = dict(channel="wechat", value="sample_channel", grantor="PRIVATE-MATERIAL", evidence="PRIVATE-EVIDENCE",
                     starts_at=(self.now-timedelta(hours=1)).isoformat(), ends_at=self.future)
        await self.write("fleet/operators/1/contacts", grant)
        await self.write("fleet/operators/1/contacts", dict(grant, value="service_only", service_id=1))
        await self.write("fleet/operators/1/contacts", dict(grant, value="not_yet", starts_at=(self.now+timedelta(days=1)).isoformat()))
        await self.write("operators", dict(name="乙主体"))
        await self.write("fleet/operators/2/contacts", dict(grant, service_id=1), 422)
        self.assertNotIn("contacts", (await self.req("GET", PUBLIC+"operators/1")).json())
        with patch.object(settings, "SEA_CONTACTS_PUBLIC_ENABLED", True):
            for url, yes, no in [("/sea/operators/1", "sample_channel", "service_only"), ("/sea/services/1", "service_only", "sample_channel")]:
                response = await self.req("GET", url)
                self.assertIn(yes, response.text)
                self.assertNotIn(no, response.text)
                self.assertNotIn("not_yet", response.text)
            self.actor = self.owner
            await self.req("DELETE", ADMIN+"fleet/contacts/1", code=403)
            await self.write("fleet/operators/1/contacts", grant, 403)
            await self.req("GET", ADMIN+"fleet/operators/1/review", code=403)
            self.actor = self.admin
            await self.req("DELETE", ADMIN+"fleet/contacts/1")
            await self.req("DELETE", ADMIN+"fleet/contacts/1")
            self.assertNotIn("contacts", (await self.req("GET", PUBLIC+"operators/1")).json())
            with patch.object(settings, "SEA_PUBLIC_ENABLED", False):
                await self.req("GET", PUBLIC+"services/1", code=404)
                self.assertNotIn("service_only", (await self.req("GET", "/api/spots/10")).text)

    async def test_media_feedback_and_candidate_permissions(self):
        self.actor = self.owner
        await self.req("POST", PUBLIC+"operator-candidates", dict(name="待审", introduction="资料"), 201)
        await self.req("POST", PUBLIC+"operator-candidates", dict(name="待审", introduction="资料", approved=True), 422)
        self.actor = self.admin
        self.db.add(Post(id=1, user_id=2, title="讨论", content="样例"))
        self.db.flush()
        self.db.add(Comment(id=1, post_id=1, user_id=2, content="钓友样例反馈"))
        key = "a"*32
        self.db.add(db.SpotMedia(key=key, kind="fleet", owner_id=1, approved=True, consent=True))
        self.db.commit()
        await self.publish("operators", photo_key=key)
        await self.write("fleet/operators/1/feedback", dict(comment_id=1, reviewed_content="旧内容", active=True), 409)
        await self.write("fleet/operators/1/feedback", dict(comment_id=1, reviewed_content="钓友样例反馈", active=True))
        with TemporaryDirectory() as folder, patch("app.api.spot_media.ROOT", Path(folder)):
            (Path(folder)/key).write_bytes(b"fixture")
            await self.req("GET", "/media/fleet/"+key)
            record = (await self.req("GET", PUBLIC+"operators/1")).json()
            self.assertEqual(len(record["feedback"]), 1)
            self.assertIn("image_url", record)
            self.db.get(Post, 1).is_hidden = True
            self.db.commit()
            self.assertEqual((await self.req("GET", PUBLIC+"operators/1")).json()["feedback"], [])
            await self.write("fleet/operators/1/feedback", dict(comment_id=1, reviewed_content="钓友样例反馈", active=True), 409)
            self.db.get(Post, 1).is_hidden = False
            self.db.commit()
            self.db.get(Comment, 1).content = "变更后尚待核对"
            self.db.commit()
            self.assertEqual((await self.req("GET", PUBLIC+"operators/1")).json()["feedback"], [])
            await self.req("PUT", "/api/media/"+key+"/consent?granted=false")
            await self.req("GET", "/media/fleet/"+key, code=404)
            self.assertNotIn("image_url", (await self.req("GET", PUBLIC+"operators/1")).json())
        await self.req("GET", PUBLIC+"operators/2", code=404)
