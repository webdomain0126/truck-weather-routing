"""The JSON API the React page talks to."""

import hashlib
import json
from datetime import datetime, timedelta, timezone

from django.conf import settings
from django.core.cache import cache
from django.http import HttpRequest, JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from .planner import TripRequest, plan_trip
from .providers import OpenMeteo, OpenRouteService, ProviderError

INTERVALS = (10, 25, 50)
MAX_LOAD_LB = 80_000  # the usual US legal limit for a loaded truck
MAX_DAYS_AHEAD = 10  # forecasts get unreliable (and run out at 16 days)
CACHE_SECONDS = 10 * 60


class BadInput(ValueError):
    """A mistake in what the user typed, shown next to the form."""


@require_GET
def health(request: HttpRequest) -> JsonResponse:
    return JsonResponse({"ok": True})


@csrf_exempt  # a public JSON API with no logins or cookies to protect
@require_POST
def plan(request: HttpRequest) -> JsonResponse:
    try:
        trip = parse_trip(request.body)
    except BadInput as e:
        return JsonResponse({"error": str(e)}, status=400)

    # The same trip asked again within 10 minutes is answered from memory:
    # quicker, and kinder to the free APIs' limits.
    key = "plan:" + hashlib.sha256(repr(trip).encode()).hexdigest()
    if (cached := cache.get(key)) is not None:
        return JsonResponse(cached)
    try:
        result = plan_trip(trip, OpenRouteService(settings.ORS_API_KEY), OpenMeteo())
    except ProviderError as e:
        return JsonResponse({"error": str(e)}, status=502)
    cache.set(key, result, CACHE_SECONDS)
    return JsonResponse(result)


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
