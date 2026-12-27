from datetime import datetime, timezone

from django.test import SimpleTestCase

from routing.planner import weather_cells
from routing.weather import BadWeather, parse_hourly, parse_places

PLACE = {"time": ["2026-12-28T08:00", "2026-12-28T09:00"], "wind_speed_10m": [12.0, None], "rain": [0.1, 0], "snowfall": [0, 0.5]}


class ReadingForecasts(SimpleTestCase):
    def test_reads_hours_in_utc_and_treats_null_as_calm(self):
        hours = parse_hourly(PLACE)
        nine = datetime(2026, 12, 28, 9, tzinfo=timezone.utc)
        self.assertEqual(hours[nine].wind_mph, 0.0)
        self.assertEqual(hours[nine].snow_in_hr, 0.5)

    def test_refuses_broken_data(self):
        broken = [
            {"time": ["2026-12-28T08:00"]},  # lists missing
            {**PLACE, "rain": [0.1]},  # wrong length
            {**PLACE, "time": ["noon", "later"]},  # bad times
            {**PLACE, "wind_speed_10m": ["fast", 1]},  # not a number
            {**PLACE, "wind_speed_10m": [-5, 1]},  # impossible value
        ]
        for place in broken:
            with self.subTest(place=place):
                with self.assertRaises(BadWeather):
                    parse_hourly(place)

    def test_one_forecast_per_place(self):
        self.assertEqual(len(parse_places([PLACE, PLACE], 2)), 2)
        with self.assertRaises(BadWeather):
            parse_places([PLACE], 2)


class WeatherCells(SimpleTestCase):
    def test_nearby_checkpoints_share_a_place(self):
        places, index = weather_cells([(-100.0, 40.0), (-100.02, 40.01), (-101.0, 40.0)])
        self.assertEqual(len(places), 2)
        self.assertEqual(index, [0, 0, 1])

    def test_long_trips_stay_under_the_limit(self):
        line = [(-120 + i * 0.05, 40.0) for i in range(1000)]  # 50 degrees of longitude
        places, index = weather_cells(line, limit=100)
        self.assertLessEqual(len(places), 100)
        self.assertEqual(len(index), len(line))
        self.assertTrue(all(0 <= i < len(places) for i in index))
