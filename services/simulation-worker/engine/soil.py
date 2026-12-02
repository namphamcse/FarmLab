"""F2: soil water balance interface placeholder."""

from .core import FarmConfig, SimulationState, SoilBalance, WeatherReading


def step(
    state: SimulationState,
    weather: WeatherReading,
    delta_sim_seconds: float,
    *,
    config: FarmConfig,
) -> SoilBalance:
    """TODO: irrigation, rain, evapotranspiration, drainage and soil capacity."""
    raise NotImplementedError("F2: soil model")
