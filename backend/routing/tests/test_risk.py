from django.test import SimpleTestCase

from routing.risk import Risk, Weather, assess, rain_risk, risk_score, snow_risk, wind_risk, wind_risk_for_load


class WindTable(SimpleTestCase):
    def test_every_band_and_boundary(self):
        cases = [
            (0, Risk.LOW), (24.9, Risk.LOW), (25, Risk.MODERATE), (34.9, Risk.MODERATE),
            (35, Risk.HIGH), (44.9, Risk.HIGH), (45, Risk.SEVERE), (54.9, Risk.SEVERE),
            (55, Risk.NO_TRAVEL), (80, Risk.NO_TRAVEL),
        ]  # fmt: skip
        for mph, level in cases:
            with self.subTest(mph=mph):
                self.assertEqual(wind_risk(mph), level)


class RainAndSnowTables(SimpleTestCase):
    def test_rain(self):
        cases = [
            (0.0, Risk.LOW), (0.09, Risk.LOW), (0.10, Risk.MODERATE), (0.25, Risk.HIGH),
            (0.49, Risk.HIGH), (0.50, Risk.SEVERE), (1.00, Risk.SEVERE), (1.01, Risk.NO_TRAVEL),
        ]  # fmt: skip
        for amount, level in cases:
            with self.subTest(rain=amount):
                self.assertEqual(rain_risk(amount), level)

    def test_snow(self):
        cases = [
            (0.4, Risk.LOW), (0.5, Risk.MODERATE), (1.0, Risk.HIGH), (2.0, Risk.SEVERE),
            (3.0, Risk.SEVERE), (3.1, Risk.NO_TRAVEL),
        ]  # fmt: skip
        for amount, level in cases:
            with self.subTest(snow=amount):
                self.assertEqual(snow_risk(amount), level)


class LoadRules(SimpleTestCase):
    def test_55_mph_stops_every_load(self):
        self.assertEqual(wind_risk_for_load(55, 0), Risk.NO_TRAVEL)

    def test_45_to_54_mph_stops_loads_over_30000_lb(self):
        self.assertEqual(wind_risk_for_load(50, 30_001), Risk.NO_TRAVEL)
        self.assertEqual(wind_risk_for_load(50, 30_000), Risk.SEVERE)  # "> 30,000", not "≥"

    def test_35_to_44_mph_is_severe_over_40000_lb(self):
        self.assertEqual(wind_risk_for_load(40, 40_001), Risk.SEVERE)
        self.assertEqual(wind_risk_for_load(40, 40_000), Risk.HIGH)

    def test_lighter_winds_ignore_the_load(self):
        self.assertEqual(wind_risk_for_load(30, 80_000), Risk.MODERATE)


class Assess(SimpleTestCase):
    def test_the_worst_condition_wins(self):
        result = assess(Weather(wind_mph=10, rain_in_hr=0.3, snow_in_hr=0.6), load_lb=10_000)
        self.assertEqual(result.risk, Risk.HIGH)
        self.assertEqual(result.reasons, ["Rain 0.30 in/hr (High)"])

    def test_the_load_can_make_wind_the_worst(self):
        result = assess(Weather(wind_mph=47, rain_in_hr=0.3, snow_in_hr=0), load_lb=35_000)
        self.assertEqual(result.risk, Risk.NO_TRAVEL)
        self.assertEqual(result.reasons, ["Wind 47 mph (No Travel)"])

    def test_calm_weather_has_no_reasons(self):
        self.assertEqual(assess(Weather(5, 0, 0), 20_000).reasons, [])


class HeatmapScore(SimpleTestCase):
    def test_glides_between_levels(self):
        self.assertEqual(risk_score(Weather(30, 0, 0), 0), 1.5)

    def test_never_below_the_real_level(self):
        # 40 mph alone scores 2.5, but with a heavy load the level is Severe (3).
        self.assertEqual(risk_score(Weather(40, 0, 0), 45_000), 3.0)

    def test_tops_out_at_4(self):
        self.assertEqual(risk_score(Weather(90, 0, 0), 0), 4.0)
