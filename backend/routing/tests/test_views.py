import json
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from django.core.cache import cache
from django.test import SimpleTestCase

from routing.tests.test_planner import FakeRouter
from routing.views import BadInput, parse_trip

NOW = datetime(2026, 12, 27, 8, 0, tzinfo=timezone.utc)
GOOD = {
    "origin": "Chicago, IL",
    "destination": "Denver, CO",
    "departure": "2026-12-28T08:00:00Z",
    "load_lb": 30000,
    "every_mi": 25,
}


def parse(**changes):
    return parse_trip(json.dumps({**GOOD, **changes}).encode(), now=NOW)


class ParseTrip(SimpleTestCase):
    def test_good_input(self):
        trip = parse()
        self.assertEqual(trip.origin, "Chicago, IL")
        self.assertEqual(trip.departure, datetime(2026, 12, 28, 8, 0, tzinfo=timezone.utc))
        self.assertEqual(trip.every_mi, 25)

    def test_mistakes_get_clear_messages(self):
        cases = [
            ({"origin": " "}, "Enter both"),
            ({"departure": "tomorrow"}, "valid departure"),
            ({"departure": "2026-12-28T08:00:00"}, "time zone"),
            ({"departure": "2026-12-20T08:00:00Z"}, "in the past"),
            ({"departure": "2027-02-01T08:00:00Z"}, "within the next 10 days"),
            ({"load_lb": "heavy"}, "load weight"),
            ({"load_lb": 90000}, "between 0 and 80,000"),
            ({"every_mi": 30}, "10, 25 or 50"),
        ]
        for change, message in cases:
            with self.subTest(change=change):
                with self.assertRaisesMessage(BadInput, message):
                    parse(**change)


def forecast(places: list, start: str, end: str, wind: float = 5) -> list[dict]:
    """Open-Meteo style hourly data for each place, like the page sends."""
    first = datetime.fromisoformat(start)
    hours = int((datetime.fromisoformat(end) - first).total_seconds() // 3600) + 1
    times = [(first + timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M") for h in range(hours)]
    return [
        {"time": times, "wind_speed_10m": [wind] * hours, "rain": [0.0] * hours, "snowfall": [None] * hours}
        for _ in places
    ]


@patch("routing.views.OpenRouteService", lambda key: FakeRouter())
class Api(SimpleTestCase):
    def setUp(self):
        cache.clear()

    def post(self, url, data):
        return self.client.post(url, data=json.dumps(data), content_type="application/json")

    def test_health(self):
        self.assertEqual(self.client.get("/api/health").json(), {"ok": True})

    def test_bad_input_is_a_400_with_a_message(self):
        response = self.post("/api/trips", {})
        self.assertEqual(response.status_code, 400)
        self.assertIn("origin", response.json()["error"])

    def test_trips_need_post(self):
        self.assertEqual(self.client.get("/api/trips").status_code, 405)

    def test_the_two_steps_end_to_end(self):
        departure = (datetime.now(timezone.utc) + timedelta(hours=2)).isoformat()
        trip = self.post("/api/trips", {**GOOD, "origin": "a", "destination": "b", "departure": departure})
        self.assertEqual(trip.status_code, 200)
        body = trip.json()
        need = body["weather"]
        self.assertGreater(len(need["checkpoints"]["points"]), 0)
        self.assertGreater(len(need["heatmap"]["points"]), 0)

        result = self.post(
            f"/api/trips/{body['trip_id']}/assess",
            {
                "checkpoints": forecast(need["checkpoints"]["points"], need["checkpoints"]["start"], need["checkpoints"]["end"], wind=50),
                "heatmap": forecast(need["heatmap"]["points"], need["heatmap"]["start"], need["heatmap"]["end"]),
            },
        )
        self.assertEqual(result.status_code, 200)
        plan = result.json()
        self.assertEqual(len(plan["routes"]), 3)
        # 50 mph everywhere with a 30,000 lb load: Severe, not No Travel (> 30,000 only).
        self.assertEqual(plan["routes"][0]["summary"]["worst"], 3)

    def test_the_same_trip_reuses_its_routes(self):
        departure = (datetime.now(timezone.utc) + timedelta(hours=2)).isoformat()
        data = {**GOOD, "origin": "a", "destination": "b", "departure": departure}
        self.assertEqual(self.post("/api/trips", data).json()["trip_id"], self.post("/api/trips", data).json()["trip_id"])

    def test_wrong_forecast_data_is_refused(self):
        departure = (datetime.now(timezone.utc) + timedelta(hours=2)).isoformat()
        body = self.post("/api/trips", {**GOOD, "origin": "a", "destination": "b", "departure": departure}).json()
        response = self.post(f"/api/trips/{body['trip_id']}/assess", {"checkpoints": [], "heatmap": []})
        self.assertEqual(response.status_code, 400)
        self.assertIn("forecast data is incomplete", response.json()["error"])

    def test_unknown_trips_have_expired(self):
        response = self.post("/api/trips/nope/assess", {"checkpoints": [], "heatmap": []})
        self.assertEqual(response.status_code, 410)
