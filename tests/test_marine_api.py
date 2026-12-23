import unittest
from unittest.mock import AsyncMock, patch

import httpx
from fastapi import FastAPI

from app.api.weather import router


class MarinePositionApiTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        app = FastAPI()
        app.include_router(router)
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test')

    async def asyncTearDown(self):
        await self.client.aclose()

    async def test_position_is_public_and_forwards_valid_coordinates(self):
        with patch('app.services.marine_service.MarineService.forecast_at', AsyncMock(return_value={'status': 'ok'})) as fetch:
            response = await self.client.get('/api/weather/marine/position', params={'latitude': 39.86, 'longitude': 119.57, 'days': 2})
        self.assertEqual(response.status_code, 200)
        fetch.assert_awaited_once_with(39.86, 119.57, 2)

    async def test_missing_and_invalid_coordinates_are_rejected(self):
        for query in ['', '?latitude=39', '?latitude=91&longitude=119', '?latitude=nan&longitude=119',
                      '?latitude=39&longitude=inf', '?latitude=39&longitude=181', '?latitude=39&longitude=119&days=4']:
            with self.subTest(query=query), patch('app.services.marine_service.MarineService.forecast_at', AsyncMock()) as fetch:
                response = await self.client.get('/api/weather/marine/position' + query)
                self.assertEqual(response.status_code, 422)
                fetch.assert_not_awaited()
