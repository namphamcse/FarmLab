"""F2: N/P/K interface placeholder."""

from .core import FarmConfig, NutrientStock, SimulationState, SoilBalance


def step(
    state: SimulationState,
    soil: SoilBalance,
    delta_sim_seconds: float,
    *,
    config: FarmConfig,
) -> NutrientStock:
    """TODO: fertilizer composition, soil mass, uptake and leaching."""
    raise NotImplementedError("F2: nutrient model")
