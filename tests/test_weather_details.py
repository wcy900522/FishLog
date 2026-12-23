import asyncio
import copy
import math
import time
import unittest
from datetime import datetime,timezone
from unittest.mock import AsyncMock,patch
import httpx
from app.services import weather_forecast as w
from app.services import met_forecast as met
from app.services.public_spots import weather_view

class WeatherDetails(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        for obj in (w.CACHE,w.FAILURES,w.INFLIGHT,w.RESTORES):obj.clear()
        for name,value in [('CACHE_DB',None),('PRIMARY_HEADSTART',.01)]:
            p=patch.object(w,name,value);p.start();self.addCleanup(p.stop)
    async def asyncTearDown(self):
        tasks=list(w.INFLIGHT.values())+list(w.RESTORES.values())
        for task in tasks:task.cancel()
        if tasks:await asyncio.gather(*tasks,return_exceptions=True)
    def sample(self,source='open-meteo',complete=False):
        now=time.time()
        d=dict(source=source,status='partial',temperature=12,latitude=38.,longitude=121.,hourly=[],daily=[])
        if complete:
            d.update(apparent_temperature=9,gusts=18)
            d['hourly']=[dict(time=now+3600,rain_probability=0,visibility=24140,pressure=1010)]
            d['daily']=[dict(time=now,sunrise=now-3600,sunset=now+3600)]
        return d
    async def test_fast_sparse_fallback_does_not_cancel_complete_primary(self):
        completed=[]
        async def primary(*args):
            await asyncio.sleep(.06);completed.append(True);return self.sample(complete=True)
        with patch.object(w,'fetch_open_meteo',primary),patch.object(w,'fetch_forecast',AsyncMock(return_value=self.sample('met-norway'))) as backup:
            data=weather_view(await w.current_weather(38,121))
        backup.assert_awaited_once();self.assertTrue(completed)
        self.assertEqual(data['source'],'open-meteo')
        for key in ('apparent_temperature','gusts'):self.assertIsNotNone(data[key])
        for key in ('rain_probability','visibility'):self.assertIsNotNone(data['forecast_now'][key])
        self.assertTrue(data['daily'][0]['sunrise']);self.assertEqual(data['forecast_now']['rain_probability'],0)
        self.assertNotIn('latitude',data);self.assertNotIn('raw_json',data)
    async def test_primary_timeout_still_returns_usable_backup(self):
        async def primary(*args):
            await asyncio.sleep(.04);return w.unavailable(*args,'timeout')
        with patch.object(w,'fetch_open_meteo',primary),patch.object(w,'fetch_forecast',AsyncMock(return_value=self.sample('met-norway'))):
            result=await w.current_weather(38,121)
        self.assertEqual(result['source'],'met-norway');self.assertEqual(result['provider_status']['open_meteo'],'unavailable')
    async def test_request_budget_and_shared_work_survive_late_primary(self):
        gate=asyncio.Event()
        async def primary(*args):await gate.wait();return self.sample(complete=True)
        with patch.object(w,'fetch_open_meteo',primary),patch.object(w,'fetch_forecast',AsyncMock(return_value=self.sample('met-norway'))),patch.object(w,'REQUEST_BUDGET',.025):
            first=await w.current_weather(38,121);self.assertTrue(first['refreshing'])
            gate.set();await w.INFLIGHT[(38.,121.)]
            self.assertEqual((await w.current_weather(38,121))['source'],'open-meteo')
    def payload(self):
        now=time.time();stamp=datetime.fromtimestamp(now-100,timezone.utc).isoformat()
        return {'properties':{'meta':{'updated_at':stamp,'units':{'air_temperature':'celsius','apparent_air_temperature':'celsius','wind_speed_of_gust':'m/s','probability_of_precipitation':'%'}},'timeseries':[{'time':stamp,'data':{'instant':{'details':{'air_temperature':10,'apparent_air_temperature':7,'wind_speed_of_gust':6}},'next_1_hours':{'summary':{'symbol_code':'rain_day'},'details':{'probability_of_precipitation':0}},'next_6_hours':{'details':{'probability_of_precipitation':80}}}}]}}
    def test_fallback_fields_units_and_zero_probability(self):
        data=met.parse_forecast(self.payload(),38,121,time.time())
        self.assertEqual(data['apparent_temperature'],7);self.assertEqual(data['gusts'],21.6)
        self.assertEqual(data['hourly'][0]['rain_probability'],0)
    def test_six_hour_probability_and_invalid_numbers_not_fabricated(self):
        p=self.payload();item=p['properties']['timeseries'][0]['data'];item['next_1_hours']['details']={}
        item['instant']['details']['wind_speed_of_gust']=True
        item['instant']['details']['apparent_air_temperature']=math.nan
        data=met.parse_forecast(p,38,121,time.time())
        self.assertIsNone(data['gusts']);self.assertIsNone(data['apparent_temperature']);self.assertIsNone(data['hourly'][0]['rain_probability'])
    async def test_solar_time_preserves_timezone_and_polar_null(self):
        req=httpx.Request('GET','https://api.met.no/weatherapi/sunrise/3.0/sun')
        response=httpx.Response(200,request=req,json={'properties':{'sunrise':{'time':'2026-12-04T07:20:00+08:00'},'sunset':{'time':'2026-12-04T16:50:00+08:00'}}})
        client=AsyncMock();client.get.return_value=response
        day=(await met.solar_day(client,39,116,1796342400))[0]
        self.assertEqual(day['sunrise'],datetime.fromisoformat('2026-12-04T07:20:00+08:00').timestamp())
        self.assertEqual(client.get.call_args.kwargs['params']['offset'],'+08:00')
        response=httpx.Response(200,request=req,json={'properties':{'sunrise':{'time':None},'sunset':{'time':None}}});client.get.return_value=response
        self.assertIsNone((await met.solar_day(client,89,0,1796342400))[0]['sunrise'])
    async def test_solar_failure_does_not_fail_weather(self):
        client=AsyncMock();client.get.side_effect=httpx.ConnectError('offline')
        self.assertEqual(await met.solar_day(client,39,116,time.time()),[])

    async def test_weather_client_uses_configured_egress_without_changing_fields(self):
        now=time.time()
        payload={'current':{'time':now,'temperature_2m':10,'apparent_temperature':7,'wind_gusts_10m':18},'current_units':{'temperature_2m':'°C','apparent_temperature':'°C','wind_gusts_10m':'km/h'},'hourly':{'time':[now+3600],'precipitation_probability':[0],'visibility':[25000]},'hourly_units':{'precipitation_probability':'%','visibility':'m'},'daily':{'time':[now],'sunrise':[now-3600],'sunset':[now+3600]}}
        client=AsyncMock();client.__aenter__.return_value=client
        client.get.return_value=httpx.Response(200,request=httpx.Request('GET','https://api.open-meteo.com/v1/forecast'),json=payload)
        with patch.object(w.settings,'WEATHER_HTTP_PROXY','http://127.0.0.1:7890'),patch.object(w.httpx,'AsyncClient',return_value=client) as factory:
            result=weather_view(await w.fetch_open_meteo(39,116))
        self.assertEqual(factory.call_args.kwargs['proxies'],'http://127.0.0.1:7890')
        self.assertEqual(result['apparent_temperature'],7);self.assertEqual(result['gusts'],18)
        self.assertEqual(result['forecast_now']['rain_probability'],0);self.assertEqual(result['forecast_now']['visibility'],25000)
        self.assertNotIn('latitude',result)
        params = client.get.call_args.kwargs['params']
        self.assertEqual(params['daily'], 'sunrise,sunset,uv_index_max')
        self.assertIn('uv_index', params['current'].split(','))
        self.assertIn('precipitation', params['hourly'].split(','))
        client.get.assert_awaited_once()

    async def test_assistant_uses_full_shared_cache_and_preserves_legacy_projection(self):
        now = time.time()
        stamp = int(now // 3600) * 3600
        keys = dict(temperature_2m=23, apparent_temperature=20, relative_humidity_2m=45,
                    wind_speed_10m=9, wind_direction_10m=5, wind_gusts_10m=18,
                    pressure_msl=1012, visibility=20_000, uv_index=0, is_day=0)
        times = [stamp + n*3600 for n in range(1, 14)]
        payload = {'timezone': 'Asia/Shanghai', 'current': {**keys, 'time': now, 'weather_code': 0},
                   'current_units': {'wind_speed_10m': 'km/h', 'wind_gusts_10m': 'km/h'},
                   'hourly_units': {'wind_speed_10m': 'km/h', 'wind_gusts_10m': 'km/h',
                                    'precipitation': 'mm', 'rain': 'mm', 'snowfall': 'cm'},
                   'hourly': {'time': times, **{key: [v]*13 for key, v in keys.items()},
                              'weather_code': [0]*12 + [71], 'precipitation_probability': [0]*12 + [25],
                              'precipitation': [0]*12 + [1.5], 'rain': [0]*12 + [0.5],
                              'snowfall': [0]*12 + [1]}}
        mock = AsyncMock(return_value=w.parse(payload, 38., 121., now))
        with patch.object(w, 'fetch_open_meteo', mock):
            before = await w.current_weather(38, 121)
            home = await w.current_weather(38, 121, home_assistant=True)
        mock.assert_awaited_once()
        original_view, home_view = weather_view(before), weather_view(home)
        self.assertEqual(original_view.pop('cache'), 'live')
        self.assertEqual(home_view.pop('cache'), 'fresh')
        self.assertEqual(original_view, home_view)
        self.assertNotIn('assistant', before)
        self.assertNotIn('_forecast_rows', home)
        self.assertEqual(len(home['hourly']), 12)
        self.assertEqual(home['assistant']['uv']['current'], 0)
        window, = home['assistant']['rain']['intervals']
        self.assertEqual(window['types'], ['sleet'])
        self.assertEqual(window['total_mm'], 1.5)
        self.assertEqual(window['start'], times[-2])

    def test_met_mm_and_clear_sky_uv_are_independently_normalized(self):
        payload = self.payload()
        props = payload['properties']
        props['meta']['units'].update(precipitation_amount='mm', ultraviolet_index_clear_sky='1')
        row = props['timeseries'][0]['data']
        row['instant']['details']['ultraviolet_index_clear_sky'] = 5.5
        row['next_1_hours']['details']['precipitation_amount'] = 0.7
        row['next_1_hours']['summary']['symbol_code'] = 'sleet_day'
        data = met.parse_forecast(payload, 38, 121, time.time())
        self.assertEqual(data['uv_clear_sky'], 5.5)
        self.assertNotIn('uv_index', data)
        self.assertEqual(data['hourly'][0]['precipitation_mm'], 0.7)
        self.assertEqual(data['hourly'][0]['precipitation_type'], 'sleet')

    async def test_current_endpoint_adds_assistant_only_on_request(self):
        from fastapi import FastAPI
        from app.api import weather

        app = FastAPI()
        app.include_router(weather.router)
        response = {'status': 'partial', 'temperature': 12, 'latitude': 38,
                    'assistant': {'warning_coverage': 'unsupported'}, 'hourly': [], 'daily': []}
        with patch.object(weather.WeatherService, 'get_current_weather', AsyncMock(return_value=response)) as service:
            async with httpx.AsyncClient(app=app, base_url='http://test') as client:
                legacy = await client.get('/api/weather/current?latitude=38&longitude=121')
                service.assert_awaited_once_with(38, 121, precise=False)
                home = await client.get('/api/weather/current?latitude=38&longitude=121&home_assistant=true')
            self.assertEqual(home.status_code, 200)
            self.assertEqual(legacy.status_code, 200)
            self.assertNotIn('assistant', legacy.json())
            self.assertNotIn('latitude', home.json())
            self.assertEqual(home.json()['assistant']['warning_coverage'], 'unsupported')
