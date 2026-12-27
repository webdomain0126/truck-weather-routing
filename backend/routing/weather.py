"""Reading the hourly forecast that the page sends.

The page fetches the forecast from Open-Meteo itself and passes Open-Meteo's
hourly data on unchanged: one object per place, like

    {"time": ["2026-12-28T08:00", ...], "wind_speed_10m": [12.5, ...],
     "rain": [0.0, ...], "snowfall": [0.0, ...]}

with wind in mph and rain and snow in inches per hour (UTC times). Why the
page and not the server: Open-Meteo's free limit counts requests per
internet address, and free hosting shares one address between many apps,
whose requests use up the same limit. From the page, every viewer uses
their own limit. The rules, risk levels and recommendation stay here on the
server.
"""

from datetime import datetime, timezone

from .risk import Weather

FIELDS = ("time", "wind_speed_10m", "rain", "snowfall")
MAX_HOURS = 24 * 17  # the forecast never covers more than 16 days


class BadWeather(ValueError):
    """Forecast data that is missing or malformed."""


def parse_places(data: object, expected: int) -> list[dict[datetime, Weather]]:
    """Checks a list of hourly forecasts, one per place, and reads them."""
    if not isinstance(data, list) or len(data) != expected:
        raise BadWeather(f"expected forecasts for {expected} places")
    return [parse_hourly(place) for place in data]


def parse_hourly(place: object) -> dict[datetime, Weather]:
    """One place's hourly forecast as {hour (UTC): Weather}. Hours with no
    value (null) count as calm, like Open-Meteo's own gaps."""
    if not isinstance(place, dict) or not all(isinstance(place.get(f), list) for f in FIELDS):
        raise BadWeather("each forecast needs time, wind_speed_10m, rain and snowfall lists")
    times = place["time"]
    if len(times) > MAX_HOURS or any(len(place[f]) != len(times) for f in FIELDS):
        raise BadWeather("the forecast lists must have the same length")
    hours = {}
    for i, time in enumerate(times):
        try:
            moment = datetime.fromisoformat(time).replace(tzinfo=timezone.utc)
        except (TypeError, ValueError) as e:
            raise BadWeather(f"bad forecast time {time!r}") from e
        hours[moment] = Weather(
            wind_mph=_number(place["wind_speed_10m"][i]),
            rain_in_hr=_number(place["rain"][i]),
            snow_in_hr=_number(place["snowfall"][i]),
        )
    return hours


def _number(value: object) -> float:
    if value is None:
        return 0.0
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value < 1000:
        raise BadWeather(f"bad forecast value {value!r}")
    return float(value)
