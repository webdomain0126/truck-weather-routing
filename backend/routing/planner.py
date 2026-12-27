"""The trip planner: routes → checkpoints → weather at arrival time → risk
→ the recommended route, plus the weather heatmap for the trip corridor.
"""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from .geo import LonLat, Sample, build_track, checkpoints, corridor_grid, haversine_mi, side_point
from .providers import Place, ProviderError, RouteLine, floor_hour, nearest_hour
from .risk import Risk, assess, risk_score

HEATMAP_HOURS = 48
MAX_ROUTES = 3
# Side points for alternative routes, as a share of the trip length:
# first close to the fastest route, then further away if those are copies.
SIDE_FRACTIONS = (0.12, -0.12, 0.25, -0.25)
MAX_DETOUR = 1.8  # an alternative may take at most 1.8× the fastest time
# Forecast places per trip: checkpoints + heatmap stay under the free
# forecast service's 600 places a minute.
MAX_WEATHER_CELLS = 300
MAX_HEATMAP_POINTS = 250


@dataclass(frozen=True)
class TripRequest:
    origin: str
    destination: str
    departure: datetime  # timezone-aware
    load_lb: float
    every_mi: int  # 10, 25 or 50


@dataclass
class Summary:
    miles: dict[str, float] = field(default_factory=dict)  # miles per risk level
    avg_risk: float = 0.0  # 0 (Low) … 4 (No Travel), weighted by miles
    worst: int = 0

    def key(self, duration_s: float) -> tuple:
        """How routes are compared, best first. No Travel comes before the
        brief's list: a route that must not be driven is never preferred
        over one that can be. Then the brief's order: fewest Severe miles,
        fewest High miles, lowest average risk, shortest time."""
        return (
            round(self.miles["no_travel"], 1),
            round(self.miles["severe"], 1),
            round(self.miles["high"], 1),
            round(self.avg_risk, 2),
            duration_s,
        )


@dataclass
class PreparedTrip:
    """A trip with its routes and checkpoints, waiting for the forecast.

    The page fetches the forecast itself (see README, "Weather"), so a trip
    is planned in two steps: prepare_trip() finds the routes and says which
    places and hours need weather; assess_trip() turns that weather into
    risk levels and the recommendation.
    """

    request: TripRequest
    origin: Place
    destination: Place
    lines: list[RouteLine]
    samples: list[list[Sample]]  # checkpoints, one list per route
    start: datetime  # the departure hour (UTC)
    trip_end: datetime  # the last hour any route needs
    weather_points: list[LonLat]  # the places that need a forecast
    sample_cell: list[int]  # for each checkpoint (all routes in order), its weather point
    grid: list[LonLat]  # heatmap points
    spacing_mi: float

    def weather_needed(self) -> dict:
        """What the page must fetch from the forecast service."""
        return {
            "checkpoints": {
                "points": [list(p) for p in self.weather_points],
                "start": self.start.isoformat(),
                "end": self.trip_end.isoformat(),
            },
            "heatmap": {
                "points": [list(p) for p in self.grid],
                "start": self.start.isoformat(),
                "end": (self.start + timedelta(hours=HEATMAP_HOURS)).isoformat(),
            },
        }


def plan_trip(request: TripRequest, router, weather) -> dict:
    """The whole plan in one call, with any forecast source that has an
    hourly(points, start, end) method (the tests use a fake one)."""
    trip = prepare_trip(request, router)
    needed = trip.weather_needed()
    route_weather = weather.hourly(trip.weather_points, trip.start, trip.trip_end)
    grid_weather = weather.hourly(trip.grid, trip.start, datetime.fromisoformat(needed["heatmap"]["end"]))
    return assess_trip(trip, route_weather, grid_weather)


def prepare_trip(request: TripRequest, router) -> PreparedTrip:
    """Finds the routes, the checkpoints and their arrival times, and the
    heatmap grid."""
    origin = router.geocode(request.origin)
    destination = router.geocode(request.destination)
    lines = candidate_routes(router, origin.point, destination.point)
    tracks = [build_track(line.coords, line.steps) for line in lines]
    samples = [checkpoints(track, request.every_mi) for track in tracks]

    start = floor_hour(request.departure)
    longest = max(t.seconds[-1] for t in tracks)
    trip_end = nearest_hour(request.departure + timedelta(seconds=longest)) + timedelta(hours=1)
    weather_points, sample_cell = weather_cells([s.point for route in samples for s in route])
    grid, spacing = heatmap_grid([line.coords for line in lines])
    return PreparedTrip(
        request, origin, destination, lines, samples, start, trip_end, weather_points, sample_cell, grid, spacing
    )


def weather_cells(points: list[LonLat], limit: int = MAX_WEATHER_CELLS) -> tuple[list[LonLat], list[int]]:
    """Groups checkpoints that are close together, so each forecast place is
    asked for once.

    Checkpoints are snapped to a grid of 0.1° (about 7 miles), which is
    about the forecast's own detail. Checkpoints of different routes on the
    same road share a place. On very long trips the grid grows until there
    are at most `limit` places, to stay within the free forecast service's
    limit of 600 places a minute. Gives back the places and, for each
    checkpoint, the index of its place.
    """
    size = 0.1
    while True:
        cells: dict[tuple[int, int], int] = {}
        index = []
        for lon, lat in points:
            key = (round(lon / size), round(lat / size))
            index.append(cells.setdefault(key, len(cells)))
        if len(cells) <= limit:
            break
        size *= 1.5
    places = [(round(x * size, 4), round(y * size, 4)) for x, y in cells]
    return places, index


def assess_trip(trip: PreparedTrip, route_weather: list[dict], grid_weather: list[dict]) -> dict:
    """Turns the forecast into risk levels, summaries, the recommended route
    and the heatmap, and returns everything the page needs, as plain data.

    `route_weather` has one {hour: Weather} per weather point, and
    `grid_weather` one per heatmap point.
    """
    request = trip.request
    routes = []
    position = 0
    for index, (line, route_samples) in enumerate(zip(trip.lines, trip.samples)):
        points = []
        for sample in route_samples:
            eta = request.departure + timedelta(seconds=sample.seconds)
            forecast = route_weather[trip.sample_cell[position]].get(nearest_hour(eta))
            position += 1
            points.append(_checkpoint(sample, eta, forecast, request.load_lb))
        summary = summarize(points)
        routes.append(
            {
                "id": index,
                "distance_mi": round(line.distance_mi, 1),
                "duration_s": round(line.duration_s),
                "arrival": (request.departure + timedelta(seconds=line.duration_s)).isoformat(),
                "geometry": thin(line.coords, 1500),
                "summary": {"miles": summary.miles, "avg_risk": summary.avg_risk, "worst": summary.worst},
                "checkpoints": points,
                "_key": summary.key(line.duration_s),
            }
        )

    # Name routes by time: Route 1 is the fastest.
    routes.sort(key=lambda r: r["duration_s"])
    for number, route in enumerate(routes, start=1):
        route["id"] = number - 1
        route["name"] = f"Route {number}" + (" (fastest)" if number == 1 else "")
    best = min(routes, key=lambda r: r["_key"])
    why = explain(best, routes)
    for route in routes:
        del route["_key"]

    return {
        "origin": {"label": trip.origin.label, "point": trip.origin.point},
        "destination": {"label": trip.destination.label, "point": trip.destination.point},
        "departure": request.departure.isoformat(),
        "load_lb": request.load_lb,
        "every_mi": request.every_mi,
        "recommended": best["id"],
        "why": why,
        "routes": routes,
        "heatmap": heatmap(trip.grid, trip.spacing_mi, grid_weather, trip.start, request.load_lb),
    }


def candidate_routes(router, a: LonLat, b: LonLat) -> list[RouteLine]:
    """Up to three different truck routes from a to b.

    The free routing API only gives alternative routes for trips under
    100 km, so the alternatives are made by routing through a point beside
    the middle of the trip, on the left and on the right. Copies of a route
    we already have, and silly detours, are skipped.
    """
    with ThreadPoolExecutor(max_workers=3) as pool:
        fastest_job = pool.submit(router.route, [a, b])
        side_jobs = [pool.submit(_try_route, router, [a, side_point(a, b, f), b]) for f in SIDE_FRACTIONS[:2]]
        routes = [fastest_job.result()]
        found = [job.result() for job in side_jobs]
    found += [_try_route(router, [a, side_point(a, b, f), b]) for f in SIDE_FRACTIONS[2:]]

    for route in found:
        if len(routes) == MAX_ROUTES:
            break
        if route is None or route.duration_s > routes[0].duration_s * MAX_DETOUR:
            continue
        if any(similar(route, kept) for kept in routes):
            continue
        routes.append(route)
    return routes


def _try_route(router, points: list[LonLat]) -> RouteLine | None:
    try:
        return router.route(points)
    except ProviderError:
        return None


def similar(a: RouteLine, b: RouteLine, near_mi: float = 0.5, share: float = 0.9) -> bool:
    """Do two routes use mostly the same roads? True when 90% of a's
    points are within half a mile of b."""
    a_points = thin(a.coords, 60)
    b_points = thin(b.coords, 600)
    close = sum(1 for p in a_points if any(haversine_mi(p, q) <= near_mi for q in b_points))
    return close >= share * len(a_points)


def _checkpoint(sample, eta: datetime, forecast, load_lb: float) -> dict:
    point = {
        "mile": round(sample.mile, 1),
        "covers_mi": round(sample.covers_mi, 2),
        "point": [round(sample.point[0], 5), round(sample.point[1], 5)],
        "eta": eta.isoformat(),
    }
    if forecast is None:
        # Beyond the forecast (more than ~16 days ahead).
        return {**point, "weather": None, "risk": None, "label": "No forecast", "reasons": []}
    result = assess(forecast, load_lb)
    return {
        **point,
        "weather": {
            "wind_mph": round(forecast.wind_mph, 1),
            "rain_in_hr": round(forecast.rain_in_hr, 3),
            "snow_in_hr": round(forecast.snow_in_hr, 3),
        },
        "risk": int(result.risk),
        "label": result.risk.label,
        "reasons": result.reasons,
    }


def summarize(points: list[dict]) -> Summary:
    """Miles at each risk level, the average risk and the worst risk."""
    miles = {level.name.lower(): 0.0 for level in Risk}
    miles["unknown"] = 0.0
    weighted = known = 0.0
    worst = 0
    for p in points:
        if p["risk"] is None:
            miles["unknown"] += p["covers_mi"]
            continue
        miles[Risk(p["risk"]).name.lower()] += p["covers_mi"]
        weighted += p["risk"] * p["covers_mi"]
        known += p["covers_mi"]
        worst = max(worst, p["risk"])
    return Summary(
        miles={k: round(v, 1) for k, v in miles.items()},
        avg_risk=round(weighted / known, 2) if known else 0.0,
        worst=worst,
    )


def explain(best: dict, routes: list[dict]) -> str:
    """One sentence on why the recommended route won. If it isn't the
    fastest, the driver's first question is "why not the fastest?", so it
    is compared with that one; otherwise with the next best route."""
    others = [r for r in routes if r is not best]
    if not others:
        return "This was the only distinct truck route found."
    fastest = routes[0]
    rival = fastest if fastest is not best else min(others, key=lambda r: r["_key"])
    reasons = [("No Travel miles", 0, " mi"), ("Severe miles", 1, " mi"), ("High miles", 2, " mi"), ("average risk", 3, "")]
    for name, i, unit in reasons:
        if best["_key"][i] != rival["_key"][i]:
            return f"Fewest {name}: {best['_key'][i]:g}{unit} vs {rival['_key'][i]:g}{unit} on {rival['name']}."
    if best["duration_s"] == rival["duration_s"]:
        return "Same risk and travel time as the other routes."
    minutes = round((rival["duration_s"] - best["duration_s"]) / 60)
    return f"Same weather risk as {rival['name']}, and {minutes} min faster."


def heatmap_grid(lines: list[list[LonLat]]) -> tuple[list[LonLat], float]:
    """Heatmap points around the routes, and their spacing in miles: at most
    MAX_HEATMAP_POINTS whatever the trip length, so the forecast request and
    the map stay fast."""
    length = max(sum(haversine_mi(a, b) for a, b in zip(line, line[1:])) for line in lines)
    width = min(60.0, max(10.0, length * 0.08))
    spacing = min(60.0, max(4.0, length / 30))
    grid = corridor_grid(lines, spacing, width)
    while len(grid) > MAX_HEATMAP_POINTS:
        spacing *= 1.3
        grid = corridor_grid(lines, spacing, width)
    return grid, spacing


def heatmap(grid: list[LonLat], spacing_mi: float, forecasts: list[dict], start: datetime, load_lb: float) -> dict:
    """The risk (0–4) at every grid point for each hour from departure,
    0 to 48 hours. Sent all at once, so the slider never waits for the
    network."""
    hours = [start + timedelta(hours=h) for h in range(HEATMAP_HOURS + 1)]
    scores = []
    for forecast in forecasts:
        row = []
        for hour in hours:
            weather = forecast.get(hour)
            row.append(risk_score(weather, load_lb) if weather else 0.0)
        scores.append(row)
    return {
        "hours": [h.isoformat() for h in hours],
        "points": [list(p) for p in grid],
        "spacing_mi": round(spacing_mi, 2),  # lets the map size each blob to fill the gaps
        "scores": scores,  # scores[point][hour], 0 (calm) to 4 (No Travel)
    }


def thin(coords: list, limit: int) -> list:
    """At most `limit` points of a line, always keeping the first and last."""
    if len(coords) <= limit:
        return [list(c) for c in coords]
    step = (len(coords) - 1) / (limit - 1)
    return [list(coords[round(i * step)]) for i in range(limit)]
