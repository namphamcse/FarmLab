"""F1: weather model interface placeholder."""

from random import Random

from .core import SimulationState, WeatherReading


def step(state: SimulationState, delta_sim_seconds: float, *, rng: Random) -> WeatherReading:
    """TODO: daily cycle, weather presets and seeded sensor output."""
    raise NotImplementedError("F1: weather model")
