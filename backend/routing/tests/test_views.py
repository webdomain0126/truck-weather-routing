import json
from datetime import datetime, timezone

from django.test import SimpleTestCase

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


class Api(SimpleTestCase):
    def test_health(self):
        self.assertEqual(self.client.get("/api/health").json(), {"ok": True})

    def test_bad_input_is_a_400_with_a_message(self):
        response = self.client.post("/api/plan", data="{}", content_type="application/json")
        self.assertEqual(response.status_code, 400)
        self.assertIn("origin", response.json()["error"])

    def test_plan_needs_post(self):
        self.assertEqual(self.client.get("/api/plan").status_code, 405)
