import asyncio
import unittest
from unittest.mock import patch, AsyncMock
from app.services import weather_forecast as w


class WeatherBudget(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        for obj in (w.CACHE,w.FAILURES,w.INFLIGHT,w.RESTORES):obj.clear()
        p=patch.object(w,'CACHE_DB',None);p.start();self.addCleanup(p.stop)

    async def asyncTearDown(self):
        tasks=list(w.INFLIGHT.values())+list(w.RESTORES.values())
        for task in tasks:task.cancel()
        if tasks:await asyncio.gather(*tasks,return_exceptions=True)

    def data(self,source='open-meteo'):
        return dict(status='partial',source=source,temperature=12,latitude=38.,longitude=121.,hourly=[])

    async def test_fast_primary_does_not_call_fallback(self):
        with patch.object(w,'fetch_open_meteo',AsyncMock(return_value=self.data())),patch.object(w,'fetch_forecast',AsyncMock()) as backup:
            value=await w.current_weather(38,121)
            self.assertEqual(value['temperature'],12);backup.assert_not_called()

    async def test_timeout_keeps_shared_refresh_and_recovers(self):
        gate=asyncio.Event();calls=[]
        async def primary(*args):calls.append(args);await gate.wait();return self.data()
        with patch.object(w,'fetch_open_meteo',primary),patch.object(w,'REQUEST_BUDGET',.03):
            values=await asyncio.gather(w.current_weather(38,121),w.current_weather(38,121))
            self.assertTrue(all(v['refreshing'] for v in values));self.assertEqual(len(calls),1)
            gate.set();await w.INFLIGHT[(38.,121.)]
            value=await w.current_weather(38,121);self.assertEqual(value['temperature'],12)

    async def test_primary_failure_uses_backup_and_rate_limit_cools_down(self):
        failed=w.unavailable(38,121,'rate_limited')
        with patch.object(w,'fetch_open_meteo',AsyncMock(return_value=failed)),patch.object(w,'fetch_forecast',AsyncMock(return_value=self.data('met-norway'))):
            self.assertEqual((await w.current_weather(38,121))['source'],'met-norway')
        w.CACHE.clear()
        with patch.object(w,'fetch_open_meteo',AsyncMock(return_value=failed)) as first,patch.object(w,'fetch_forecast',AsyncMock(return_value=failed)):
            value=await w.current_weather(38,121);self.assertEqual(value['retry_after_seconds'],120)
            await w.current_weather(38,121);self.assertEqual(first.await_count,1)
