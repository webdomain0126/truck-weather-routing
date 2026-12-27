"""Distances and positions along a route line.

Coordinates are (lon, lat) pairs, the GeoJSON order that the routing API
and the map both use.
"""

import math
from bisect import bisect_left
from dataclasses import dataclass

EARTH_RADIUS_MI = 3958.8
KM_PER_MI = 1.609344

LonLat = tuple[float, float]


def haversine_mi(a: LonLat, b: LonLat) -> float:
    """The distance in miles between two points on the Earth."""
    lon1, lat1, lon2, lat2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 2 * EARTH_RADIUS_MI * math.asin(math.sqrt(min(1.0, h)))


@dataclass(frozen=True)
class Track:
    """A route line where every point knows how far along (miles) and how
    long after departure (seconds) the truck reaches it."""

    coords: list[LonLat]
    miles: list[float]  # distance from the start, one per point
    seconds: list[float]  # travel time from the start, one per point

    @property
    def total_miles(self) -> float:
        return self.miles[-1]

    def at_mile(self, mile: float) -> tuple[LonLat, float]:
        """The position and travel time at `mile` from the start, found
        between the two nearest points of the line."""
        mile = max(0.0, min(mile, self.total_miles))
        i = bisect_left(self.miles, mile)
        if i == 0:
            return self.coords[0], self.seconds[0]
        a, b = self.miles[i - 1], self.miles[i]
        t = 0.0 if b == a else (mile - a) / (b - a)
        (x1, y1), (x2, y2) = self.coords[i - 1], self.coords[i]
        point = (x1 + (x2 - x1) * t, y1 + (y2 - y1) * t)
        seconds = self.seconds[i - 1] + (self.seconds[i] - self.seconds[i - 1]) * t
        return point, seconds


def build_track(coords: list[LonLat], steps: list[tuple[int, int, float]]) -> Track:
    """Builds a Track from a route line and its driving steps.

    Each step is (first point index, last point index, duration in seconds),
    as given by the routing API. A step's time is shared out between its
    points by distance, so a slow city street and a fast highway each keep
    their own speed. That makes the arrival times at checkpoints much more
    accurate than spreading the total time evenly.
    """
    miles = [0.0]
    for a, b in zip(coords, coords[1:]):
        miles.append(miles[-1] + haversine_mi(a, b))

    seconds = [0.0] * len(coords)
    for first, last, duration in steps:
        span = miles[last] - miles[first]
        for i in range(first + 1, last + 1):
            share = (miles[i] - miles[i - 1]) / span if span > 0 else 1 / (last - first)
            seconds[i] = seconds[i - 1] + duration * share
    # Points after the last step (if any) keep the last known time.
    for i in range(1, len(seconds)):
        seconds[i] = max(seconds[i], seconds[i - 1])
    return Track(coords=coords, miles=miles, seconds=seconds)


@dataclass(frozen=True)
class Sample:
    mile: float
    point: LonLat
    seconds: float  # travel time from departure
    covers_mi: float  # the stretch of road this checkpoint stands for


def checkpoints(track: Track, every_mi: float) -> list[Sample]:
    """A checkpoint every `every_mi` miles, plus the start and the end.

    Each checkpoint stands for the road from itself to the next one, so the
    stretches add up to the whole route. That is how "Severe miles" are
    counted.
    """
    if every_mi <= 0:
        raise ValueError("every_mi must be positive")
    marks = [0.0]
    while marks[-1] + every_mi < track.total_miles:
        marks.append(marks[-1] + every_mi)
    marks.append(track.total_miles)

    samples = []
    for i, mile in enumerate(marks):
        point, seconds = track.at_mile(mile)
        covers = marks[i + 1] - mile if i + 1 < len(marks) else 0.0
        samples.append(Sample(mile=mile, point=point, seconds=seconds, covers_mi=covers))
    return samples


def side_point(a: LonLat, b: LonLat, fraction: float) -> LonLat:
    """A point beside the middle of the line a→b, `fraction` of its length
    to the left (positive) or right (negative). Routing through it gives a
    real alternative route instead of a copy of the fastest one."""
    mid_lon, mid_lat = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
    # Work in a flat local frame where one unit is the same distance north
    # and east, then turn the direction a→b by 90 degrees.
    scale = math.cos(math.radians(mid_lat)) or 1e-9
    dx, dy = (b[0] - a[0]) * scale, b[1] - a[1]
    return (mid_lon - dy * fraction / scale, mid_lat + dx * fraction)


def corridor_grid(lines: list[list[LonLat]], spacing_mi: float, width_mi: float) -> list[LonLat]:
    """Points on a regular grid that lie within `width_mi` of any route:
    the area where the weather heatmap is drawn."""
    lons = [p[0] for line in lines for p in line]
    lats = [p[1] for line in lines for p in line]
    mid_lat = (min(lats) + max(lats)) / 2
    deg_lat = spacing_mi / 69.0
    deg_lon = spacing_mi / (69.0 * max(0.2, math.cos(math.radians(mid_lat))))
    pad_lat, pad_lon = width_mi / 69.0, width_mi / 69.0 / max(0.2, math.cos(math.radians(mid_lat)))

    # Compare against a thinned copy of each line: much faster, and the
    # grid is coarse anyway.
    near = [p for line in lines for p in line[:: max(1, len(line) // 400)]]
    grid = []
    lat = min(lats) - pad_lat
    while lat <= max(lats) + pad_lat:
        lon = min(lons) - pad_lon
        while lon <= max(lons) + pad_lon:
            if any(haversine_mi((lon, lat), p) <= width_mi for p in near):
                grid.append((round(lon, 4), round(lat, 4)))
            lon += deg_lon
        lat += deg_lat
    return grid
