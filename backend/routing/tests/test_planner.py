from datetime import datetime, timedelta, timezone

from django.test import SimpleTestCase

from routing.planner import TripRequest, plan_trip, summarize
from routing.providers import Place, ProviderError, RouteLine
from routing.risk import Weather

DEPART = datetime(2026, 12, 28, 8, 0, tzinfo=timezone.utc)


def line(lon: float, length: int = 4, hours_per_point: float = 1.0) -> RouteLine:
    """A route going north along longitude `lon`, ~69 miles per point."""
    coords = [(lon, float(i)) for i in range(length)]
    duration = hours_per_point * 3600 * (length - 1)
    return RouteLine(coords, [(0, length - 1, duration)], 69.09 * (length - 1), duration)


class FakeRouter:
    """Routes: the direct one along lon 0; through the west (left) side
    point along lon -1; through the east (right) side point along lon 1."""

    def __init__(self, routes=None, fail_sides=False):
        self.routes = routes or {"direct": line(0), "left": line(-1, hours_per_point=1.2), "right": line(1, hours_per_point=1.1)}
        self.fail_sides = fail_sides

    def geocode(self, text):
        return Place(text.title(), (0.0, 0.0) if text == "a" else (0.0, 3.0))

    def route(self, points):
        if len(points) == 2:
            return self.routes["direct"]
        if self.fail_sides:
            raise ProviderError("no road")
        side = "left" if points[1][0] < 0 else "right"
        return self.routes[side]


class FakeWeather:
    """Calm everywhere, except `storms`: a set of longitudes with 50 mph wind."""

    def __init__(self, storms=()):
        self.storms = set(storms)
        self.calls = []

    def hourly(self, points, start, end):
        self.calls.append((len(points), start, end))
        hours = [start + timedelta(hours=h) for h in range(int((end - start).total_seconds() // 3600) + 1)]
        return [
            {h: Weather(50 if round(p[0]) in self.storms else 5, 0, 0) for h in hours}
            for p in points
        ]


def request(load=20_000, every=25):
    return TripRequest("a", "b", DEPART, load, every)


class PlanTrip(SimpleTestCase):
    def test_three_routes_named_by_time(self):
        result = plan_trip(request(), FakeRouter(), FakeWeather())
        self.assertEqual([r["name"] for r in result["routes"]], ["Route 1 (fastest)", "Route 2", "Route 3"])
        durations = [r["duration_s"] for r in result["routes"]]
        self.assertEqual(durations, sorted(durations))

    def test_calm_weather_recommends_the_fastest(self):
        result = plan_trip(request(), FakeRouter(), FakeWeather())
        self.assertEqual(result["recommended"], 0)
        self.assertIn("faster", result["why"])

    def test_a_storm_on_the_fastest_route_moves_the_recommendation(self):
        # 50 mph on the direct route (lon 0): Severe for a 20,000 lb load.
        result = plan_trip(request(), FakeRouter(), FakeWeather(storms={0}))
        best = result["routes"][result["recommended"]]
        self.assertNotEqual(best["name"], "Route 1 (fastest)")
        self.assertEqual(best["summary"]["miles"]["severe"], 0)
        self.assertIn("Fewest Severe miles", result["why"])

    def test_heavy_loads_turn_severe_wind_into_no_travel(self):
        result = plan_trip(request(load=35_000), FakeRouter(), FakeWeather(storms={0}))
        fastest = result["routes"][0]
        self.assertGreater(fastest["summary"]["miles"]["no_travel"], 0)
        self.assertEqual(fastest["summary"]["worst"], 4)
        self.assertIn("No Travel", result["why"])

    def test_checkpoints_use_the_arrival_time(self):
        result = plan_trip(request(every=50), FakeRouter(), FakeWeather())
        points = result["routes"][0]["checkpoints"]
        self.assertEqual(points[0]["eta"], DEPART.isoformat())
        self.assertEqual(points[-1]["eta"], (DEPART + timedelta(hours=3)).isoformat())
        self.assertEqual([p["mile"] for p in points], [0, 50, 100, 150, 200, 207.3])

    def test_heatmap_has_49_hours_for_every_point(self):
        result = plan_trip(request(), FakeRouter(), FakeWeather())
        heat = result["heatmap"]
        self.assertEqual(len(heat["hours"]), 49)
        self.assertEqual(len(heat["scores"]), len(heat["points"]))
        self.assertTrue(all(len(row) == 49 for row in heat["scores"]))

    def test_copies_of_the_same_route_are_dropped(self):
        same = line(0)
        router = FakeRouter(routes={"direct": same, "left": same, "right": line(1)})
        result = plan_trip(request(), router, FakeWeather())
        self.assertEqual(len(result["routes"]), 2)

    def test_still_works_when_no_alternative_exists(self):
        result = plan_trip(request(), FakeRouter(fail_sides=True), FakeWeather())
        self.assertEqual(len(result["routes"]), 1)
        self.assertEqual(result["why"], "This was the only distinct truck route found.")

    def test_silly_detours_are_skipped(self):
        router = FakeRouter(routes={"direct": line(0), "left": line(-1, hours_per_point=3), "right": line(1)})
        result = plan_trip(request(), router, FakeWeather())
        self.assertEqual(len(result["routes"]), 2)


class Summaries(SimpleTestCase):
    def test_miles_and_weighted_average(self):
        points = [
            {"risk": 0, "covers_mi": 30},
            {"risk": 3, "covers_mi": 10},
            {"risk": None, "covers_mi": 5},
            {"risk": 0, "covers_mi": 0},
        ]
        summary = summarize(points)
        self.assertEqual(summary.miles["low"], 30)
        self.assertEqual(summary.miles["severe"], 10)
        self.assertEqual(summary.miles["unknown"], 5)
        self.assertEqual(summary.avg_risk, 0.75)  # (0×30 + 3×10) / 40
        self.assertEqual(summary.worst, 3)
