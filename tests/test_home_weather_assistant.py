import unittest
from datetime import datetime, timezone

from app.services import weather_assistant as assistant
from app.services import weather_assistant_rules as rules


NOW = datetime.fromisoformat('2026-06-15T23:30:00+08:00').timestamp()
END_OF_HOUR = NOW + 1800


def reading(**changes):
    return dict(temperature=23, apparent_temperature=22, weather='晴', weather_code=0,
                wind_speed=9, gusts=18, pressure=1012, pressure_type='msl',
                uv_index=1, visibility=9500, precipitation_mm=0, rain_probability=0) | changes


def current(**changes):
    return reading(
        source='open-meteo', timezone='Asia/Shanghai', status='ok',
        data_kind='model_current', observed_at=NOW - 900,
        retrieved_at=datetime.fromtimestamp(NOW, timezone.utc).isoformat(),
        daily=[{'time': NOW - 23.5 * 3600, 'sunrise': NOW - 18 * 3600,
                'sunset': NOW - 4 * 3600, 'uv_index_max': 4}],
    ) | changes


def forecast(**changes):
    return [reading(time=END_OF_HOUR + i * 3600, **changes) for i in range(13)]


class WeatherAssistantTests(unittest.TestCase):
    def evaluate(self, data=None, rows=None):
        return assistant.summarize(current() if data is None else data,
                                   forecast() if rows is None else rows, NOW)

    def test_dry_and_complete(self):
        result = self.evaluate()
        self.assertEqual(result['rain'], {'intervals': [], 'continuous': False, 'incomplete': False})
        self.assertEqual(result['assessment']['state'], 'good')
        self.assertEqual(result['uv']['daily_max'], 4)
        self.assertEqual(result['pressure_trend']['direction'], 'steady')

    def test_rollup_uses_provider_time_bounds_and_peak_probability(self):
        rows = forecast()
        rows[0].update(weather='雨', weather_code=61, rain_probability=9, precipitation_mm=1)
        rows[1].update(weather='雨', weather_code=63, rain_probability=60, precipitation_mm=2)
        rows[4].update(rain_probability=30, precipitation_mm=None)
        result = self.evaluate(rows=rows)
        first, second = result['rain']['intervals']
        self.assertEqual((first['start'], first['end']), (END_OF_HOUR - 3600, END_OF_HOUR + 3600))
        self.assertEqual(first['types'], ['rain'])
        self.assertEqual(first['max_probability'], 60)
        self.assertEqual(first['total_mm'], 3)
        self.assertEqual(second['max_probability'], 30)
        self.assertIsNone(second['total_mm'])
        self.assertEqual(result['assessment']['state'], 'caution')

    def test_continuous_and_gap(self):
        rows = forecast(weather='小雨', weather_code=61, precipitation_mm=0.2)
        self.assertTrue(self.evaluate(rows=rows)['rain']['continuous'])
        rows.pop(5)
        rain = self.evaluate(rows=rows)['rain']
        self.assertTrue(rain['incomplete'])
        self.assertFalse(rain['continuous'])
        self.assertEqual(len(rain['intervals']), 2)

    def test_explicit_amount_and_type_override_low_probability(self):
        rows = forecast(rain_probability=10)
        rows[0].update(precipitation_mm=0.1)
        rows[1].update(weather='雪', weather_code=71)
        rows[2].update(precipitation_type='sleet')
        self.assertEqual(self.evaluate(rows=rows)['rain']['intervals'][0]['types'], ['snow', 'sleet'])

    def test_precipitation_coverage_does_not_infer_zero(self):
        rows = forecast()
        rows[0].update(precipitation_mm=None, rain_probability=None)
        rows[1].update(precipitation_mm=0, rain_probability=None)
        result = self.evaluate(rows=rows)
        self.assertTrue(result['rain']['incomplete'])
        self.assertEqual(result['assessment']['state'], 'caution')

    def test_met_forward_period_and_missing_adjusted_uv(self):
        start = END_OF_HOUR - 3600
        rows = forecast()
        for row in rows:
            row['time'] -= 3600
            row['uv_index'] = None
        rows[0].update(precipitation_type='sleet', precipitation_mm=1, rain_probability=None)
        data = current(source='met-norway', uv_index=None, uv_clear_sky=8,
                       data_kind='hourly_forecast', forecast_valid_at=start, observed_at=None)
        result = self.evaluate(data, rows)
        self.assertEqual(result['rain']['intervals'][0]['start'], start)
        self.assertEqual(result['rain']['intervals'][0]['end'], END_OF_HOUR)
        self.assertIsNone(result['uv']['current'])
        self.assertEqual(result['uv']['clear_sky'], 8)
        self.assertEqual(result['assessment']['state'], 'caution')

    def test_danger_precedes_missing_and_stale_data(self):
        rows = forecast()
        rows[4].update(weather='雷暴', weather_code=96)
        rows[6].update(gusts=rules.GUST_DANGER_KMH)
        result = self.evaluate(current(temperature=None, visibility=None, status='stale'), rows)
        self.assertEqual(result['assessment']['state'], 'avoid')
        self.assertEqual([row['code'] for row in result['assessment']['hazards']],
                         ['thunder_hail', 'strong_gusts'])
        self.assertIn('expired', [row['code'] for row in result['assessment']['reasons']])

    def test_danger_retains_distinct_and_consecutive_periods(self):
        rows = forecast()
        for index in (0, 1, 3):
            rows[index].update(weather='雷暴', weather_code=95)
        hazard, = self.evaluate(rows=rows)['assessment']['hazards']
        self.assertEqual(hazard['periods'], [
            {'start': END_OF_HOUR - 3600, 'end': END_OF_HOUR + 3600},
            {'start': END_OF_HOUR + 2 * 3600, 'end': END_OF_HOUR + 3 * 3600},
        ])

    def test_weather_wind_visibility_and_temperature_thresholds(self):
        cases = [
            (current(wind_speed=rules.WIND_CAUTION_KMH), 'caution', 'wind'),
            (current(gusts=rules.GUST_CAUTION_KMH), 'caution', 'gusts'),
            (current(wind_speed=rules.WIND_DANGER_KMH), 'avoid', 'strong_wind'),
            (current(visibility=0), 'avoid', 'very_low_visibility'),
            (current(apparent_temperature=-20), 'avoid', 'extreme_cold'),
            (current(temperature=40), 'avoid', 'extreme_heat'),
            (current(weather='雷暴', weather_code=95), 'avoid', 'thunder'),
            (current(weather='雨', weather_code=67), 'avoid', 'ice'),
        ]
        for data, state, reason in cases:
            with self.subTest(reason=reason):
                decision = self.evaluate(data)['assessment']
                self.assertEqual(decision['state'], state)
                self.assertIn(reason, decision['primary'])

    def test_validity_and_core_fields(self):
        for data in (current(uv_index=None), current(pressure=None), current(apparent_temperature=None)):
            self.assertEqual(self.evaluate(data)['assessment']['state'], 'good')
        for data in (current(observed_at=None), current(status='stale'), current(retrieved_at='unknown')):
            self.assertEqual(self.evaluate(data)['assessment']['state'], 'caution')
        result = self.evaluate(current(gusts=None))['assessment']
        self.assertEqual(result['state'], 'unknown')
        self.assertIn('阵风', result['missing'])
        self.assertEqual(result['basis']['wind_speed'], 9)

    def test_pressure_exact_interpolated_and_type_isolation(self):
        rows = forecast(pressure=1015)
        result = self.evaluate(rows=rows)['pressure_trend']
        self.assertEqual(result['delta_hpa'], 3)
        self.assertEqual(result['direction'], 'up')
        self.assertTrue(result['interpolated'])
        self.assertEqual(result['end'] - result['start'], 3 * 3600)
        result = self.evaluate(rows=forecast(pressure=1007))['pressure_trend']
        self.assertEqual((result['delta_hpa'], result['direction']), (-5, 'down'))
        rows[2]['pressure_type'] = 'surface'
        self.assertIsNone(self.evaluate(rows=rows)['pressure_trend'])
        self.assertIsNone(self.evaluate(rows=forecast()[4:])['pressure_trend'])
        surface = self.evaluate(current(pressure_type='surface', observed_at=END_OF_HOUR - 3600),
                                forecast(pressure_type='surface'))['pressure_trend']
        self.assertEqual(surface['type'], 'surface')
        self.assertFalse(surface['interpolated'])

    def test_every_clothing_boundary_and_actual_temperature_fallback(self):
        for t, expected in ((-10.01, 'freezing'), (-10, 'cold'), (0, 'cool'), (10, 'mild'),
                            (18, 'warm'), (25, 'hot'), (30, 'very_hot')):
            self.assertEqual(self.evaluate(current(apparent_temperature=t))['clothing']['band'], expected)
        rows = forecast(precipitation_mm=1, gusts=35)
        clothing = self.evaluate(current(apparent_temperature=None, temperature=32, uv_index=6), rows)['clothing']
        self.assertEqual(clothing['band'], 'very_hot')
        self.assertTrue(clothing['uses_air_temperature'])
        self.assertEqual(clothing['extras'], ['wind', 'wet', 'heat', 'uv'])
        self.assertIsNone(self.evaluate(current(apparent_temperature=None, temperature=None))['clothing']['band'])

    def test_uvi_boundaries_and_local_day_windows(self):
        for index, expected in ((None, None), (0, 'low'), (2.9, 'low'), (3, 'moderate'),
                                (6, 'high'), (8, 'very_high'), (11, 'extreme')):
            self.assertEqual(assistant.uv_level(index), expected)
        rows = forecast(uv_index=0)
        rows.extend([reading(time=END_OF_HOUR - 2 * 3600, uv_index=3),
                     reading(time=END_OF_HOUR - 3600, uv_index=8),
                     reading(time=END_OF_HOUR, uv_index=6)])
        uv = self.evaluate(current(uv_index=0), rows)['uv']
        self.assertEqual(uv['current'], 0)
        self.assertEqual(uv['intervals'], [{'start': END_OF_HOUR - 3 * 3600, 'end': END_OF_HOUR, 'peak': 8}])
        self.assertEqual(uv['upcoming_peak'], 6)
        self.assertEqual(self.evaluate()['warning_coverage'], 'unsupported')

    def test_timezone_not_server_day_and_one_solar_event(self):
        event = datetime.fromisoformat('2026-06-15T00:15:00+08:00').timestamp()
        result = self.evaluate(current(daily=[{'time': event, 'sunset': event + 15 * 3600, 'uv_index_max': 0}]))
        self.assertEqual(result['sunset'], event + 15 * 3600)
        self.assertIsNone(result['sunrise'])
        self.assertEqual(result['uv']['daily_max'], 0)
