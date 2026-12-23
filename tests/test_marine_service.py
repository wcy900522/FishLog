import asyncio
import unittest
from unittest.mock import AsyncMock, patch

from app.services.marine_service import MarineService, _cache, _locks, normalize_value


class _Response:
    def __init__(self, payload):
        self.payload = payload
    def raise_for_status(self):
        return None
    def json(self):
        return self.payload


class _Client:
    def __init__(self, responses):
        self.responses = responses
        self.calls = []
    async def __aenter__(self):
        return self
    async def __aexit__(self, *args):
        return None
    async def get(self, url, params):
        self.calls.append((url, params))
        return _Response(self.responses[0] if 'marine-api' in url else self.responses[1])


class MarineServiceTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        _cache.clear()
        _locks.clear()

    def test_normalize_provider_units_to_meters_per_second(self):
        self.assertEqual(normalize_value(36, 'km/h', 'ocean_current_velocity'), 10)
        self.assertAlmostEqual(normalize_value(10, 'kn', 'wind_speed_10m'), 5.1444)
        self.assertIsNone(normalize_value(True, 'm/s', 'wind_speed_10m'))

    async def test_fetch_merges_sources_and_uses_response_units(self):
        marine = {
            'latitude': 39.8, 'longitude': 119.6,
            'hourly_units': {'wave_height': 'm', 'ocean_current_velocity': 'km/h'},
            'hourly': {'time': [1700000000], 'wave_height': [1.2], 'ocean_current_velocity': [36]},
        }
        weather = {
            'latitude': 39.8, 'longitude': 119.6,
            'hourly_units': {'wind_speed_10m': 'm/s'},
            'hourly': {'time': [1700000000], 'wind_speed_10m': [4]},
        }
        client = _Client((marine, weather))
        with patch('app.services.marine_service.httpx.AsyncClient', return_value=client):
            result = await MarineService._fetch('qinhuangdao', 1)
        self.assertEqual(result['status'], 'ok')
        self.assertEqual(result['hourly'][0]['ocean_current_velocity'], 10)
        self.assertEqual(result['units']['ocean_current_velocity'], 'm/s')
        self.assertEqual(result['grid_points']['marine'], {'latitude': 39.8, 'longitude': 119.6})
        self.assertEqual(client.calls[0][1]['forecast_days'], 1)

    async def test_fetch_is_unavailable_when_no_measurements_exist(self):
        marine = {
            'latitude': 39.8, 'longitude': 119.6,
            'hourly_units': {'wave_height': 'm'},
            'hourly': {'time': [1700000000], 'wave_height': [None]},
        }
        client = _Client((marine, {'error': 'bad'}))
        with patch('app.services.marine_service.httpx.AsyncClient', return_value=client):
            result = await MarineService._fetch('qinhuangdao', 1)
        self.assertEqual(result['status'], 'unavailable')
        self.assertEqual(result['hourly'], [])

    async def test_fetch_preserves_weather_when_marine_fails(self):
        weather = {
            'hourly_units': {'wind_speed_10m': 'm/s'},
            'hourly': {'time': [1700000000], 'wind_speed_10m': [4]},
        }
        with patch('app.services.marine_service.httpx.AsyncClient', return_value=_Client(({'error': 'bad'}, weather))):
            result = await MarineService._fetch('qinhuangdao', 1)
        self.assertEqual(result['status'], 'partial')
        self.assertFalse(result['marine_available'])
        self.assertTrue(result['weather_available'])
        self.assertEqual(result['hourly'][0]['wind_speed_10m'], 4)

    async def test_forecast_coalesces_concurrent_requests(self):
        calls = 0
        async def fake_fetch(region, days):
            nonlocal calls
            calls += 1
            await asyncio.sleep(0)
            return {'status': 'ok', 'region': region, 'hourly': []}
        with patch.object(MarineService, '_fetch', side_effect=fake_fetch):
            results = await asyncio.gather(*[MarineService.forecast('qinhuangdao', 1) for _ in range(5)])
        self.assertEqual(calls, 1)
        self.assertEqual(results[0], results[-1])

    async def test_position_uses_coordinates_without_selecting_a_preset_region(self):
        fetch = AsyncMock(return_value={'status': 'ok'})
        with patch.object(MarineService, '_fetch_point', fetch):
            await MarineService.forecast_at(38.12345, 121.45678)
        region = fetch.call_args.args[0]
        self.assertEqual(region['id'], 'current_position')
        self.assertEqual((region['latitude'], region['longitude']), (38.12, 121.46))
        self.assertTrue(fetch.call_args.kwargs['check_distance'])

    async def test_nearby_positions_share_cache_and_inflight_work(self):
        fetch = AsyncMock(return_value={'status': 'ok'})
        with patch.object(MarineService, '_fetch_point', fetch):
            await asyncio.gather(
                MarineService.forecast_at(39.8601, 119.5701),
                MarineService.forecast_at(39.8602, 119.5702),
            )
        self.assertEqual(fetch.await_count, 1)

    async def test_position_cache_and_lock_storage_are_bounded(self):
        with patch.object(MarineService, '_fetch_point', AsyncMock(return_value={'status': 'ok'})):
            for i in range(140):
                await MarineService.forecast_at(39 + i / 100, 119.5)
        self.assertLessEqual(len(_cache), 128)
        self.assertLessEqual(len(_locks), 8)

    async def test_invalid_coordinates_never_reach_provider(self):
        for lat, lon in [(float('nan'), 119), (39, float('inf')), (91, 119), (39, -181), (True, 119)]:
            with self.subTest(latitude=lat, longitude=lon), self.assertRaises(ValueError):
                await MarineService.forecast_at(lat, lon)

    async def test_far_marine_grid_is_hidden_but_local_weather_remains(self):
        marine = {'latitude': 39.8, 'longitude': 119.6,
                  'hourly_units': {'wave_height': 'm'},
                  'hourly': {'time': [1700000000], 'wave_height': [1.2]}}
        weather = {'latitude': 39.9, 'longitude': 116.4,
                   'hourly_units': {'wind_speed_10m': 'm/s'},
                   'hourly': {'time': [1700000000], 'wind_speed_10m': [3]}}
        with patch('app.services.marine_service.httpx.AsyncClient', return_value=_Client((marine, weather))):
            result = await MarineService.forecast_at(39.9, 116.4)
        self.assertEqual(result['marine_coverage'], 'grid_too_far')
        self.assertGreater(result['marine_grid_distance_km'], 30)
        self.assertFalse(result['marine_available'])
        self.assertEqual(result['status'], 'partial')
        self.assertNotIn('wave_height', result['hourly'][0])
        self.assertEqual(result['hourly'][0]['wind_speed_10m'], 3)

    async def test_nearby_marine_grid_is_available(self):
        marine = {'latitude': 39.8, 'longitude': 119.6,
                  'hourly_units': {'wave_height': 'm'},
                  'hourly': {'time': [1700000000], 'wave_height': [1.2]}}
        with patch('app.services.marine_service.httpx.AsyncClient', return_value=_Client((marine, {}))):
            result = await MarineService.forecast_at(39.86, 119.57)
        self.assertEqual(result['marine_coverage'], 'available')
        self.assertLess(result['marine_grid_distance_km'], 30)
        self.assertTrue(result['marine_available'])

    async def test_unknown_grid_is_not_presented_as_local_marine_data(self):
        marine = {'hourly_units': {'wave_height': 'm'},
                  'hourly': {'time': [1700000000], 'wave_height': [1.2]}}
        with patch('app.services.marine_service.httpx.AsyncClient', return_value=_Client((marine, {}))):
            result = await MarineService.forecast_at(39.86, 119.57)
        self.assertEqual(result['marine_coverage'], 'unknown_grid')
        self.assertEqual(result['hourly'], [])


if __name__ == '__main__':
    unittest.main()
