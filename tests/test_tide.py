import asyncio
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from zoneinfo import ZoneInfo

import httpx
from fastapi import FastAPI
from app.api.weather import router
from app.core.deps import get_current_user
from app.services import marine_service as marine


class TideTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.db = patch.object(marine, '_TIDE_DB', Path(self.temp.name) / 'tide.sqlite')
        self.db.start()
        self.addCleanup(self.db.stop)
        self.key = patch.object(marine.settings, 'WORLDTIDES_API_KEY', 'test-key')
        self.key.start()
        self.addCleanup(self.key.stop)
        marine._locks.clear()
        self.place = marine.MarineService.region('qinhuangdao')

    async def test_persistent_cache_is_per_user_and_coalesces(self):
        fetch = AsyncMock(return_value={'status': 'ok', 'heights': []})
        with patch.object(marine.MarineService, '_fetch_tide', fetch):
            await asyncio.gather(*[marine.MarineService.tide(self.place, 1) for _ in range(4)])
            marine._locks.clear()  # Simulate losing process-local cache/locks.
            await marine.MarineService.tide(self.place, 1)
            self.assertEqual(fetch.await_count, 1)
            await marine.MarineService.tide(self.place, 2)
            self.assertEqual(fetch.await_count, 2)

    async def test_daily_limit_and_failure_cache_prevent_repeat_spending(self):
        fetch = AsyncMock(return_value={'status': 'unavailable'})
        with patch.object(marine.MarineService, '_fetch_tide', fetch):
            for i in range(6):
                result = await marine.MarineService.tide({**self.place, 'latitude': 39+i/100}, 1)
            self.assertEqual(result['status'], 'limited')
            await marine.MarineService.tide({**self.place, 'latitude': 39}, 1)
            self.assertEqual(fetch.await_count, 5)

    async def test_global_limit_survives_new_users(self):
        with patch.object(marine.MarineService, '_fetch_tide', AsyncMock(return_value={'status':'ok'})) as fetch:
            for uid in range(41):
                result = await marine.MarineService.tide(self.place, uid)
            self.assertEqual(result['status'], 'limited')
            self.assertEqual(fetch.await_count, 40)

    async def test_unconfigured_never_calls_provider(self):
        with patch.object(marine.settings, 'WORLDTIDES_API_KEY', None), patch.object(marine.MarineService, '_fetch_tide', AsyncMock()) as fetch:
            self.assertEqual((await marine.MarineService.tide(self.place, 1))['status'], 'unconfigured')
            fetch.assert_not_awaited()

    async def test_provider_normalization_and_secret_not_in_url(self):
        payload = {'status':200, 'responseDatum':'MSL', 'responseLat':39.8, 'responseLon':119.6,
                   'copyright':'test attribution', 'callCount':2,
                   'heights':[{'dt':1793894400, 'height':-0.4}, {'dt':True, 'height':2}, {'dt':1793898000, 'height':True}],
                   'extremes':[{'dt':1793894400, 'height':-0.4, 'type':'Low'}]}
        def handler(request):
            self.assertEqual(request.method, 'POST')
            self.assertNotIn('test-key', str(request.url))
            self.assertIn(b'key=test-key', request.content)
            return httpx.Response(200, json=payload)
        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        with patch.object(marine.httpx, 'AsyncClient', return_value=client):
            result = await marine.MarineService._fetch_tide(self.place, datetime.now(ZoneInfo('Asia/Shanghai')).date(), 3)
        self.assertEqual(result['datum'], 'MSL')
        self.assertEqual(len(result['heights']), 1)
        self.assertEqual(result['extremes'][0]['type'], 'low')
        self.assertNotIn('test-key', str(result))

    async def test_malformed_provider_arrays_are_unavailable(self):
        client = httpx.AsyncClient(transport=httpx.MockTransport(lambda _: httpx.Response(200,json={'status':200,'responseLat':39.8,'responseLon':119.6,'heights':None,'extremes':{}})))
        with patch.object(marine.httpx, 'AsyncClient', return_value=client):
            result = await marine.MarineService._fetch_tide(self.place, datetime.now(ZoneInfo('Asia/Shanghai')).date(), 3)
        self.assertEqual(result['status'], 'unavailable')

    async def test_distant_tide_station_is_not_shown_as_local(self):
        client = httpx.AsyncClient(transport=httpx.MockTransport(lambda _: httpx.Response(200,json={'status':200,'responseLat':10,'responseLon':100,'heights':[{'dt':1793894400,'height':1}]})))
        with patch.object(marine.httpx, 'AsyncClient', return_value=client):
            result = await marine.MarineService._fetch_tide(self.place, datetime.now(ZoneInfo('Asia/Shanghai')).date(), 3)
        self.assertEqual(result['status'], 'unavailable')
        self.assertNotIn('heights',result)

    async def test_api_auth_validation_and_private_response(self):
        app = FastAPI()
        app.include_router(router)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as client:
            # Override authentication with the same explicit denial to avoid a real DB dependency.
            from fastapi import HTTPException
            async def deny():
                raise HTTPException(status_code=401)
            app.dependency_overrides[get_current_user] = deny
            with patch.object(marine.MarineService, 'tide', AsyncMock(return_value={'status':'ok'})) as fetch:
                self.assertEqual((await client.get('/api/weather/tide?region=qinhuangdao')).status_code, 401)
                fetch.assert_not_awaited()
                app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=7)
                for query in ['', '?latitude=nan&longitude=119', '?region=qinhuangdao&latitude=39', '?region=qinhuangdao&days=8']:
                    self.assertEqual((await client.get('/api/weather/tide'+query)).status_code,422)
                response = await client.get('/api/weather/tide?region=qinhuangdao')
                self.assertEqual(response.status_code,200)
                self.assertEqual(response.headers['cache-control'], 'private, no-store')
                self.assertEqual(fetch.call_args.kwargs['user_id'],7)
