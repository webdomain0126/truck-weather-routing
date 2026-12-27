"""Weather risk rules from the assessment brief.

Every checkpoint gets one risk level: the worst of its wind, rain and snow
levels, after the load-weight rules are applied to the wind.
"""

from dataclasses import dataclass
from enum import IntEnum


class Risk(IntEnum):
    """Risk levels, ordered from best to worst so they can be compared."""

    LOW = 0
    MODERATE = 1
    HIGH = 2
    SEVERE = 3
    NO_TRAVEL = 4

    @property
    def label(self) -> str:
        return self.name.replace("_", " ").title()


def _level(value: float, limits: tuple[float, float, float, float], last_inclusive: bool) -> Risk:
    """Find the level of `value` from the four upper limits of Low, Moderate,
    High and Severe.

    The brief writes ranges like "0.25–0.50" and "0.50–1.00"; a value on a
    boundary belongs to the higher level (0.25 in/hr of rain is High), except
    for the last step of rain and snow, where the brief says "> 1.00" for No
    Travel, so exactly 1.00 is still Severe (`last_inclusive`).
    """
    low, moderate, high, severe = limits
    if value < low:
        return Risk.LOW
    if value < moderate:
        return Risk.MODERATE
    if value < high:
        return Risk.HIGH
    if value < severe or (last_inclusive and value == severe):
        return Risk.SEVERE
    return Risk.NO_TRAVEL


def wind_risk(mph: float) -> Risk:
    """Wind: <25 Low, 25–34 Moderate, 35–44 High, 45–54 Severe, ≥55 No Travel."""
    return _level(mph, (25, 35, 45, 55), last_inclusive=False)


def rain_risk(in_per_hr: float) -> Risk:
    """Rain: <0.10 Low, 0.10–0.25 Moderate, 0.25–0.50 High, 0.50–1.00 Severe,
    >1.00 No Travel."""
    return _level(in_per_hr, (0.10, 0.25, 0.50, 1.00), last_inclusive=True)


def snow_risk(in_per_hr: float) -> Risk:
    """Snow: <0.5 Low, 0.5–1.0 Moderate, 1.0–2.0 High, 2.0–3.0 Severe,
    >3.0 No Travel."""
    return _level(in_per_hr, (0.5, 1.0, 2.0, 3.0), last_inclusive=True)


def wind_risk_for_load(mph: float, load_lb: float) -> Risk:
    """Wind level after the load rules: a heavy truck is more likely to tip
    over in strong side winds.

    - ≥55 mph: No Travel for any load (already in the wind table)
    - 45–54 mph and more than 30,000 lb: No Travel
    - 35–44 mph and more than 40,000 lb: Severe
    """
    level = wind_risk(mph)
    if level == Risk.SEVERE and load_lb > 30_000:
        return Risk.NO_TRAVEL
    if level == Risk.HIGH and load_lb > 40_000:
        return Risk.SEVERE
    return level


@dataclass(frozen=True)
class Weather:
    """The weather at one place and hour."""

    wind_mph: float
    rain_in_hr: float
    snow_in_hr: float


@dataclass(frozen=True)
class Assessment:
    risk: Risk
    reasons: list[str]  # what made it this bad, like "Wind 47 mph (Severe)"


def assess(weather: Weather, load_lb: float) -> Assessment:
    """The checkpoint's risk: the worst of wind (with the load rules), rain
    and snow."""
    parts = [
        ("Wind", wind_risk_for_load(weather.wind_mph, load_lb), f"{weather.wind_mph:.0f} mph"),
        ("Rain", rain_risk(weather.rain_in_hr), f"{weather.rain_in_hr:.2f} in/hr"),
        ("Snow", snow_risk(weather.snow_in_hr), f"{weather.snow_in_hr:.2f} in/hr"),
    ]
    worst = max(level for _, level, _ in parts)
    reasons = [
        f"{name} {amount} ({level.label})" for name, level, amount in parts if level == worst and worst > Risk.LOW
    ]
    return Assessment(risk=worst, reasons=reasons)


def _smooth(value: float, limits: tuple[float, float, float, float]) -> float:
    """Like the level, but gliding between levels: 30 mph of wind (halfway
    between 25 and 35) gives 1.5. Used only to draw a smooth heatmap."""
    edges = (0.0, *limits)
    for i in range(4):
        if value < edges[i + 1]:
            return i + (value - edges[i]) / (edges[i + 1] - edges[i])
    return 4.0


def risk_score(weather: Weather, load_lb: float) -> float:
    """A smooth 0–4 score for the heatmap: never lower than the real risk
    level (so the load rules count), and growing smoothly in between."""
    score = max(
        _smooth(weather.wind_mph, (25, 35, 45, 55)),
        _smooth(weather.rain_in_hr, (0.10, 0.25, 0.50, 1.00)),
        _smooth(weather.snow_in_hr, (0.5, 1.0, 2.0, 3.0)),
    )
    return round(max(score, float(assess(weather, load_lb).risk)), 2)
