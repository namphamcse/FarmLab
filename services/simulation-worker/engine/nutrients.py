"""F2: N/P/K nutrient conversion, plant uptake, and drainage leaching model."""

from __future__ import annotations

import math

from config.parameters import DEFAULT_SOIL_PARAMS, SoilModelParams
from .core import FarmConfig, NutrientStock, SimulationState, SoilBalance, SoilType


def _require_finite_non_negative(value: float, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"{name} must be a finite number")
    if value < 0.0:
        raise ValueError(f"{name} must be >= 0")
    return float(value)


def fertilizer_to_nutrients(
    fertilizer_kg: float,
    n_percent: float,
    p2o5_percent: float,
    k2o_percent: float,
    *,
    params: SoilModelParams = DEFAULT_SOIL_PARAMS,
) -> NutrientStock:
    """Convert fertilizer mass (kg) and N-P2O5-K2O percentages to elemental N, P, K (g)."""
    mass_kg = _require_finite_non_negative(fertilizer_kg, "fertilizer_kg")
    if mass_kg <= 0.0:
        raise ValueError("fertilizer_kg must be > 0")

    n_pct = _require_finite_non_negative(n_percent, "n_percent")
    p2o5_pct = _require_finite_non_negative(p2o5_percent, "p2o5_percent")
    k2o_pct = _require_finite_non_negative(k2o_percent, "k2o_percent")

    for label, pct in (("n_percent", n_pct), ("p2o5_percent", p2o5_pct), ("k2o_percent", k2o_pct)):
        if pct > 100.0:
            raise ValueError(f"{label} must be <= 100")

    total_pct = n_pct + p2o5_pct + k2o_pct
    if total_pct <= 0.0:
        raise ValueError("Sum of n_percent, p2o5_percent, and k2o_percent must be > 0")
    if total_pct > 100.0 + 1e-9:
        raise ValueError("Sum of n_percent, p2o5_percent, and k2o_percent must be <= 100")

    total_grams = mass_kg * 1000.0
    return NutrientStock(
        nitrogen_g=total_grams * (n_pct / 100.0),
        phosphorus_g=total_grams * (p2o5_pct / 100.0) * params.p_from_p2o5,
        potassium_g=total_grams * (k2o_pct / 100.0) * params.k_from_k2o,
    )


def leach_nutrients(
    nutrients: NutrientStock,
    *,
    soil_water_mm: float,
    drainage_mm: float,
    soil_type: SoilType,
    params: SoilModelParams = DEFAULT_SOIL_PARAMS,
) -> NutrientStock:
    """Apply drainage-driven nutrient leaching to elemental N/P/K stock."""
    drained = _require_finite_non_negative(drainage_mm, "drainage_mm")
    water = _require_finite_non_negative(soil_water_mm, "soil_water_mm")
    if drained == 0.0:
        return nutrients

    profile = params.profile_for(soil_type)
    water_pool_mm = max(water + drained, params.soil_depth_mm * 0.1)
    leach_ratio = drained / water_pool_mm

    n_loss_factor = math.exp(-params.nitrogen_leach_coeff * profile.leaching_multiplier * leach_ratio)
    p_loss_factor = math.exp(-params.phosphorus_leach_coeff * profile.leaching_multiplier * leach_ratio)
    k_loss_factor = math.exp(-params.potassium_leach_coeff * profile.leaching_multiplier * leach_ratio)

    return NutrientStock(
        nitrogen_g=max(0.0, nutrients.nitrogen_g * n_loss_factor),
        phosphorus_g=max(0.0, nutrients.phosphorus_g * p_loss_factor),
        potassium_g=max(0.0, nutrients.potassium_g * k_loss_factor),
    )


def step(
    state: SimulationState,
    soil: SoilBalance,
    delta_sim_seconds: float,
    *,
    config: FarmConfig,
    params: SoilModelParams = DEFAULT_SOIL_PARAMS,
) -> NutrientStock:
    """Advance elemental N/P/K stock for one simulation tick (uptake + leaching)."""
    dt_seconds = _require_finite_non_negative(delta_sim_seconds, "delta_sim_seconds")
    _require_finite_non_negative(soil.drainage_mm, "soil.drainage_mm")
    _require_finite_non_negative(soil.soil_water_mm, "soil.soil_water_mm")

    soil_type = config["soil"]["type"]
    profile = params.profile_for(soil_type)
    field_capacity_mm = params.soil_depth_mm * profile.field_capacity_percent / 100.0
    moisture_factor = min(1.0, max(0.0, soil.soil_water_mm / field_capacity_mm))
    dt_hours = dt_seconds / 3600.0

    n_after_uptake = max(
        0.0,
        state.nutrients.nitrogen_g
        * math.exp(-params.nitrogen_uptake_per_hour * moisture_factor * dt_hours),
    )
    p_after_uptake = max(
        0.0,
        state.nutrients.phosphorus_g
        * math.exp(-params.phosphorus_uptake_per_hour * moisture_factor * dt_hours),
    )
    k_after_uptake = max(
        0.0,
        state.nutrients.potassium_g
        * math.exp(-params.potassium_uptake_per_hour * moisture_factor * dt_hours),
    )

    after_uptake = NutrientStock(
        nitrogen_g=n_after_uptake,
        phosphorus_g=p_after_uptake,
        potassium_g=k_after_uptake,
    )
    return leach_nutrients(
        after_uptake,
        soil_water_mm=soil.soil_water_mm,
        drainage_mm=soil.drainage_mm,
        soil_type=soil_type,
        params=params,
    )
