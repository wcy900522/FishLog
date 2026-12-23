import unittest
from unittest.mock import patch
import httpx
import test_sea_foundation as foundation
from app.core.config import get_db, settings
from app.core.deps import get_current_user
from app.main import app


class SeaTemplateTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        await foundation.SeaFoundationTest.asyncSetUp(self)
        await self.client.aclose()
        app.dependency_overrides.update(
            {get_db: self.app.dependency_overrides[get_db], get_current_user: self.app.dependency_overrides[get_current_user]})
        for dep in (get_db, get_current_user):
            self.addCleanup(app.dependency_overrides.pop, dep)
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")

    async def asyncTearDown(self): await foundation.SeaFoundationTest.asyncTearDown(self)

    async def test_forms_gate_and_routes(self):
        for url in ("/sea/catches", "/sea/records"):
            r = await self.client.get(url)
            self.assertEqual(r.status_code, 200)
            self.assertIn("海钓", r.text)
        for url in ("/logs/create", "/logs/1/edit"):
            r = await self.client.get(url)
            self.assertEqual(r.status_code, 200)
            self.assertIn("sea-observation", r.text)
        with patch.object(settings, "SEA_PUBLIC_ENABLED", False):
            self.assertEqual((await self.client.get("/sea/catches")).status_code, 404)
            self.assertNotIn("sea-observation", (await self.client.get("/logs/create")).text)
