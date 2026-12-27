"""The JSON API the React page talks to."""

import hashlib
import json
import uuid
from datetime import datetime, timedelta, timezone

from django.conf import settings
from django.core.cache import cache
from django.http import HttpRequest, JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from .planner import TripRequest, assess_trip, prepare_trip
from .providers import OpenRouteService, ProviderError
from .weather import BadWeather, parse_places

INTERVALS = (10, 25, 50)
MAX_LOAD_LB = 80_000  # the usual US legal limit for a loaded truck
MAX_DAYS_AHEAD = 10  # forecasts get unreliable (and run out at 16 days)
CACHE_SECONDS = 60 * 60


class BadInput(ValueError):
    """A mistake in what the user typed, shown next to the form."""


@require_GET
def health(request: HttpRequest) -> JsonResponse:
    return JsonResponse({"ok": True})


@csrf_exempt  # a public JSON API with no logins or cookies to protect
@require_POST
def create_trip(request: HttpRequest) -> JsonResponse:
    """Step 1: finds the routes and checkpoints, and says which places and
    hours need a forecast. The page fetches that forecast, then calls
    assess_trip."""
    try:
        trip_request = parse_trip(request.body)
    except BadInput as e:
        return JsonResponse({"error": str(e)}, status=400)

    # The same trip asked again within the hour reuses its routes: quicker,
    # and kinder to the routing service's daily limit.
    request_key = "routes:" + hashlib.sha256(repr(trip_request).encode()).hexdigest()
    trip_id = cache.get(request_key)
    if trip_id is None or cache.get(_trip_key(trip_id)) is None:
        try:
            trip = prepare_trip(trip_request, OpenRouteService(settings.ORS_API_KEY))
        except ProviderError as e:
            return JsonResponse({"error": str(e)}, status=502)
        trip_id = uuid.uuid4().hex
        cache.set(_trip_key(trip_id), trip, CACHE_SECONDS)
        cache.set(request_key, trip_id, CACHE_SECONDS)
    trip = cache.get(_trip_key(trip_id))
    return JsonResponse({"trip_id": trip_id, "weather": trip.weather_needed()})


@csrf_exempt
@require_POST
def assess(request: HttpRequest, trip_id: str) -> JsonResponse:
    """Step 2: the page sends the forecast; the server applies the risk
    rules and returns the routes, the recommendation and the heatmap."""
    trip = cache.get(_trip_key(trip_id))
    if trip is None:
        return JsonResponse({"error": "This trip has expired. Please plan it again."}, status=410)
    try:
        data = json.loads(request.body or b"{}")
        route_weather = parse_places(data.get("checkpoints"), len(trip.weather_points))
        grid_weather = parse_places(data.get("heatmap"), len(trip.grid))
    except (json.JSONDecodeError, AttributeError, BadWeather) as e:
        return JsonResponse({"error": f"The forecast data is incomplete ({e}). Please try again."}, status=400)
    return JsonResponse(assess_trip(trip, route_weather, grid_weather))


def _trip_key(trip_id: str) -> str:
    return f"trip:{trip_id}"


def parse_trip(body: bytes, now: datetime | None = None) -> TripRequest:
    """Checks the form data and turns it into a TripRequest."""
    try:
        data = json.loads(body or b"{}")
    except json.JSONDecodeError as e:
        raise BadInput("The request is not valid JSON.") from e
    if not isinstance(data, dict):
        raise BadInput("The request must be a JSON object.")

    origin = str(data.get("origin", "")).strip()
    destination = str(data.get("destination", "")).strip()
    if not origin or not destination:
        raise BadInput("Enter both an origin and a destination.")
    if len(origin) > 200 or len(destination) > 200:
        raise BadInput("Place names can be at most 200 characters.")

    try:
        departure = datetime.fromisoformat(str(data.get("departure", "")).replace("Z", "+00:00"))
    except ValueError as e:
        raise BadInput("Enter a valid departure date and time.") from e
    if departure.tzinfo is None:
        raise BadInput("The departure time needs a time zone, like 2026-12-28T08:00:00Z.")
    departure = departure.astimezone(timezone.utc)
    now = now or datetime.now(timezone.utc)
    if departure < now - timedelta(hours=1):
        raise BadInput("The departure time is in the past.")
    if departure > now + timedelta(days=MAX_DAYS_AHEAD):
        raise BadInput(f"Choose a departure within the next {MAX_DAYS_AHEAD} days, while forecasts are reliable.")

    try:
        load_lb = float(data.get("load_lb"))
    except (TypeError, ValueError) as e:
        raise BadInput("Enter the load weight in pounds.") from e
    if not 0 <= load_lb <= MAX_LOAD_LB:
        raise BadInput(f"The load weight must be between 0 and {MAX_LOAD_LB:,} lb.")

    try:
        every_mi = int(data.get("every_mi", 25))
    except (TypeError, ValueError) as e:
        raise BadInput("Choose a checkpoint interval of 10, 25 or 50 miles.") from e
    if every_mi not in INTERVALS:
        raise BadInput("Choose a checkpoint interval of 10, 25 or 50 miles.")

    return TripRequest(origin, destination, departure, load_lb, every_mi)
