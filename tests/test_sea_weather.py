import unittest
from unittest.mock import AsyncMock,patch
from test_sea_foundation import SeaFoundationTest
from app.api import spots
from app.services.tianditu import TiandituProvider

class Weather(SeaFoundationTest):
 async def test_legacy_city_reference_and_privacy(self):
  for province,city,result in [('北京','北京',{'name':'北京市','province':None}),('浙江','杭州',{'name':'杭州市','province':'浙江省'}),('北京市','北京市',{'name':'北京','province':'北京市'})]:
   spot=self.db.get(type(self.spot),10);spot.province=province;spot.city=city;self.db.commit();self.db.expunge_all()
   item=dict(result,place_type='administrative',latitude=39,longitude=116)
   with patch.object(TiandituProvider,'administrative',AsyncMock(return_value={'results':[item]})),patch.object(spots.WeatherService,'get_current_weather',AsyncMock(return_value={'status':'ok','latitude':38.987654,'hourly':[]})) as weather:
    data=await self.request('GET','/api/spots/10/weather');weather.assert_awaited_once_with(39.0,116.0,precise=False)
    self.assertEqual(data['location']['coordinate_accuracy'],'administrative');self.assertNotIn('38.987654',str(data))
   for items in [[item,item],[dict(item,province='广东省')],[dict(item,place_type='poi')]]:
    with patch.object(TiandituProvider,'administrative',AsyncMock(return_value={'results':items})),patch.object(spots.WeatherService,'get_current_weather',AsyncMock()) as weather:
     self.assertEqual((await self.request('GET','/api/spots/10/weather'))['status'],'unavailable');weather.assert_not_awaited()
  print('PASS 3 legacy/canonical administrative names, 9 ambiguous/wrong province/non-administrative cases, coordinate projection')
if __name__ == '__main__':
 unittest.main(defaultTest='Weather.test_legacy_city_reference_and_privacy')
