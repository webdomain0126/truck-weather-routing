"""The outside services: OpenRouteService for places and truck routes,
Open-Meteo for the weather forecast.

Each one is a small class, so the trip planner can be tested with fake
versions that need no internet.
"""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import requests

from .geo import KM_PER_MI, LonLat
from .risk import Weather

TIMEOUT = 20  # seconds for one request


class ProviderError(Exception):
    """A problem with an outside service, with a message the user can read."""


@dataclass(frozen=True)
class Place:
    label: str
    point: LonLat


@dataclass(frozen=True)
class RouteLine:
    coords: list[LonLat]
    steps: list[tuple[int, int, float]]  # (first point, last point, seconds)
    distance_mi: float
    duration_s: float


class OpenRouteService:
    """Geocoding and heavy-goods-vehicle routes from openrouteservice.

    The service moved from api.openrouteservice.org to api.heigit.org in
    November 2026 (same keys, new paths)."""

    BASE = "https://api.heigit.org"

    def __init__(self, api_key: str, session: requests.Session | None = None):
        if not api_key:
            raise ProviderError("The server has no ORS_API_KEY. Add it to the .env file.")
        self.api_key = api_key
        self.http = session or requests.Session()

    def geocode(self, text: str) -> Place:
        """Turns "Chicago, IL" into a point. "41.88,-87.63" (lat,lon) is
        also accepted and used as it is."""
        point = _parse_lat_lon(text)
        if point:
            return Place(label=text, point=point)
        data = self._get("/pelias/v1/search", {"text": text, "size": 1})
        features = data.get("features") or []
        if not features:
            raise ProviderError(f"Couldn't find a place called '{text}'.")
        lon, lat = features[0]["geometry"]["coordinates"]
        return Place(label=features[0]["properties"].get("label", text), point=(lon, lat))

    def route(self, points: list[LonLat]) -> RouteLine:
        """A truck route through `points` (start, maybe a via point, end)."""
        body = {
            "coordinates": [list(p) for p in points],
            # -1: snap each point to the nearest road, however far. A via
            # point beside the route may be in a field.
            "radiuses": [-1] * len(points),
            "instructions": True,
        }
        data = self._post("/openrouteservice/v2/directions/driving-hgv/geojson", body)
        feature = data["features"][0]
        props = feature["properties"]
        steps = [
            (step["way_points"][0], step["way_points"][1], float(step["duration"]))
            for segment in props["segments"]
            for step in segment.get("steps", [])
        ]
        return RouteLine(
            coords=[(c[0], c[1]) for c in feature["geometry"]["coordinates"]],
            steps=steps,
            distance_mi=props["summary"]["distance"] / 1000 / KM_PER_MI,
            duration_s=float(props["summary"]["duration"]),
        )

    def _get(self, path: str, params: dict) -> dict:
        return self._send("GET", path, params={**params, "api_key": self.api_key})

    def _post(self, path: str, body: dict) -> dict:
        return self._send("POST", path, json=body, headers={"Authorization": self.api_key})

    def _send(self, method: str, path: str, **kwargs) -> dict:
        try:
            response = self.http.request(method, self.BASE + path, timeout=TIMEOUT, **kwargs)
        except requests.RequestException as e:
            raise ProviderError("Couldn't reach the routing service. Please try again.") from e
        if response.status_code == 403 or response.status_code == 401:
            raise ProviderError("The routing service refused the API key. Check ORS_API_KEY.")
        if response.status_code == 429:
            raise ProviderError("Too many routing requests right now. Please wait a minute.")
        if not response.ok:
            message = _error_message(response)
            raise ProviderError(f"The routing service couldn't plan this trip: {message}")
        return response.json()


class OpenMeteo:
    """Hourly forecasts from open-meteo.com (free, no key)."""

    URL = "https://api.open-meteo.com/v1/forecast"
    BATCH = 100  # places per request

    def __init__(self, session: requests.Session | None = None):
        self.http = session or requests.Session()

    def hourly(self, points: list[LonLat], start: datetime, end: datetime) -> list[dict[datetime, Weather]]:
        """For each point, the weather of every hour from `start` to `end`
        (UTC, whole hours)."""
        batches = [points[i : i + self.BATCH] for i in range(0, len(points), self.BATCH)]
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(lambda batch: self._fetch(batch, start, end), batches))
        return [hours for batch in results for hours in batch]

    def _fetch(self, points: list[LonLat], start: datetime, end: datetime) -> list[dict[datetime, Weather]]:
        params = {
            "latitude": ",".join(f"{p[1]:.4f}" for p in points),
            "longitude": ",".join(f"{p[0]:.4f}" for p in points),
            "hourly": "wind_speed_10m,rain,snowfall",
            "wind_speed_unit": "mph",
            "precipitation_unit": "inch",  # rain and snowfall in inches
            "timezone": "GMT",
            "start_hour": start.strftime("%Y-%m-%dT%H:00"),
            "end_hour": end.strftime("%Y-%m-%dT%H:00"),
        }
        try:
            response = self.http.get(self.URL, params=params, timeout=TIMEOUT)
        except requests.RequestException as e:
            raise ProviderError("Couldn't reach the weather service. Please try again.") from e
        if not response.ok:
            raise ProviderError(f"The weather service failed: {_error_message(response)}")
        data = response.json()
        places = data if isinstance(data, list) else [data]  # one place → one object
        return [_hours(place["hourly"]) for place in places]


def _hours(hourly: dict) -> dict[datetime, Weather]:
    hours = {}
    for i, time in enumerate(hourly["time"]):
        moment = datetime.fromisoformat(time).replace(tzinfo=timezone.utc)
        hours[moment] = Weather(
            wind_mph=hourly["wind_speed_10m"][i] or 0.0,
            rain_in_hr=hourly["rain"][i] or 0.0,
            snow_in_hr=hourly["snowfall"][i] or 0.0,
        )
    return hours


def floor_hour(moment: datetime) -> datetime:
    return moment.replace(minute=0, second=0, microsecond=0)


def nearest_hour(moment: datetime) -> datetime:
    return floor_hour(moment + timedelta(minutes=30))


def _parse_lat_lon(text: str) -> LonLat | None:
    parts = text.replace(" ", "").split(",")
    if len(parts) != 2:
        return None
    try:
        lat, lon = float(parts[0]), float(parts[1])
    except ValueError:
        return None
    if -90 <= lat <= 90 and -180 <= lon <= 180:
        return (lon, lat)
    return None


def _error_message(response: requests.Response) -> str:
    try:
        data = response.json()
    except ValueError:
        return f"error {response.status_code}"
    if isinstance(data.get("reason"), str):  # Open-Meteo: {"error": true, "reason": "..."}
        return data["reason"]
    error = data.get("error")
    if isinstance(error, dict):
        return str(error.get("message") or error)
    return str(error or response.reason)
