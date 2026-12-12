"""Seeded weather presets with a daylight cycle in Vietnam time (UTC+7)."""

from datetime import timedelta, timezone
from math import isfinite, pi, sin
from random import Random

from .core import SimulationState, WeatherReading

VIETNAM_TIME_ZONE = timezone(timedelta(hours=7))

# Night temperature, daytime warming, peak lux, baseline humidity, rain and wind.
PRESETS = {
    "sunny": (21.0, 11.0, 75_000.0, 58.0, 0.0, 2.0),
    "cloudy": (20.0, 7.0, 30_000.0, 73.0, 0.0, 3.0),
    "rainy": (19.0, 5.0, 14_000.0, 89.0, 6.0, 4.0),
    "storm": (18.0, 3.0, 6_000.0, 95.0, 24.0, 12.0),
}


def step(state: SimulationState, delta_sim_seconds: float, *, rng: Random) -> WeatherReading:
    """Return weather at the end of the tick using the run's seeded RNG."""
    if not isfinite(delta_sim_seconds) or delta_sim_seconds < 0:
        raise ValueError("delta_sim_seconds must be finite and non-negative")
    when = (state.simulated_time + timedelta(seconds=delta_sim_seconds)).astimezone(
        VIETNAM_TIME_ZONE
    )
    hour = when.hour + when.minute / 60 + when.second / 3600 + when.microsecond / 3.6e9
    daylight = sin(pi * (hour - 6) / 12) if 6 < hour < 18 else 0.0
    low, warming, peak_lux, humidity, rain, wind = PRESETS[state.weather_preset]
    return WeatherReading(
        temperature_c=low + warming * daylight + rng.uniform(-0.6, 0.6),
        air_humidity_percent=min(100.0, max(0.0, humidity - 9 * daylight + rng.uniform(-2, 2))),
        light_lux=peak_lux * daylight * rng.uniform(0.93, 1.0),
        rainfall_mm_h=rain * rng.uniform(0.8, 1.2),
        wind_speed_m_s=wind * rng.uniform(0.75, 1.25),
    )
