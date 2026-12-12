"""Unit tests for F2 soil water balance, NPK conversions, and telemetry helpers."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from config.parameters import (
    DEFAULT_SOIL_PARAMS,
    dry_soil_mass_kg,
    initial_nutrient_stock,
    initialize_simulation_state,
    to_telemetry_sensors,
)
from engine import nutrients, soil
from engine.core import FarmConfig, NutrientStock, WeatherReading
from engine.soil import compute_evapotranspiration_mm


def _make_config(
    *,
    soil_type: str = "loam",
    area_m2: float = 100.0,
    initial_moisture_percent: float = 30.0,
) -> FarmConfig:
    return {
        "name": "Farm F2 Test",
        "area_m2": area_m2,
        "weather": "sunny",
        "soil": {
            "type": soil_type,  # type: ignore[typeddict-item]
            "initial_moisture_percent": initial_moisture_percent,
        },
        "simulation": {
            "speed_multiplier": 60,
            "random_seed": 42,
        },
    }


def _make_weather(
    *,
    rainfall_mm_h: float = 0.0,
    temperature_c: float = 28.0,
    air_humidity_percent: float = 65.0,
    light_lux: float = 55_000.0,
    wind_speed_m_s: float = 2.0,
) -> WeatherReading:
    return WeatherReading(
        temperature_c=temperature_c,
        air_humidity_percent=air_humidity_percent,
        light_lux=light_lux,
        rainfall_mm_h=rainfall_mm_h,
        wind_speed_m_s=wind_speed_m_s,
    )


def test_rain_6_mm_h_for_30_min_adds_3_mm_before_losses_and_conserves_mass():
    config = _make_config(soil_type="loam", initial_moisture_percent=30.0)
    state = initialize_simulation_state(
        config,
        simulated_time=datetime(2026, 10, 24, 12, 0, tzinfo=UTC),
    )
    assert state.soil_water_mm == pytest.approx(60.0)

    dry_weather = _make_weather(rainfall_mm_h=0.0)
    rainy_weather = _make_weather(rainfall_mm_h=6.0)

    dry_balance = soil.step(state, dry_weather, 1800.0, config=config)
    rainy_balance = soil.step(state, rainy_weather, 1800.0, config=config)

    # Same ET losses aside from tiny moisture-factor difference (< 0.05 mm); ~3 mm net gain.
    assert rainy_balance.soil_water_mm - dry_balance.soil_water_mm == pytest.approx(3.0, abs=0.05)
    assert rainy_balance.drainage_mm == pytest.approx(0.0)

    rain_mm = 6.0 * (1800.0 / 3600.0)
    et_mm = compute_evapotranspiration_mm(
        state.soil_water_mm + rain_mm,
        rainy_weather,
        1800.0,
        config=config,
    )
    assert rainy_balance.soil_water_mm + rainy_balance.drainage_mm + et_mm == pytest.approx(
        state.soil_water_mm + rain_mm,
        abs=1e-9,
    )


def test_drainage_differs_across_soil_types_above_field_capacity():
    weather = _make_weather(rainfall_mm_h=0.0, temperature_c=20.0, air_humidity_percent=95.0, light_lux=0.0)
    # 45% initial moisture -> 90 mm water, above field capacity for sandy (36mm), loam (64mm), clay (80mm).
    balances = {}
    for soil_type in ("sandy", "loam", "clay"):
        cfg = _make_config(soil_type=soil_type, initial_moisture_percent=45.0)
        state = initialize_simulation_state(cfg, simulated_time=datetime(2026, 10, 24, 12, 0, tzinfo=UTC))
        balances[soil_type] = soil.step(state, weather, 3600.0, config=cfg)

    assert balances["sandy"].drainage_mm > balances["loam"].drainage_mm > balances["clay"].drainage_mm > 0.0


def test_fertilizer_npk_conversion_and_telemetry_roundtrip():
    config = _make_config(soil_type="loam", area_m2=100.0, initial_moisture_percent=30.0)
    state = initialize_simulation_state(
        config,
        simulated_time=datetime(2026, 10, 24, 12, 0, tzinfo=UTC),
    )
    mass_kg = dry_soil_mass_kg(config)
    # 100 m2 * 0.2 m * 1300 kg/m3 = 26,000 kg
    assert mass_kg == pytest.approx(26_000.0)
    assert initial_nutrient_stock(config).nitrogen_g == pytest.approx(120.0 * 26.0)

    weather = _make_weather()
    sensors_initial = to_telemetry_sensors(state, config, weather=weather)
    assert sensors_initial["soil_moisture_percent"] == pytest.approx(30.0)
    assert sensors_initial["nitrogen_mg_kg"] == pytest.approx(120.0)
    assert sensors_initial["phosphorus_mg_kg"] == pytest.approx(45.0)
    assert sensors_initial["potassium_mg_kg"] == pytest.approx(180.0)

    added = nutrients.fertilizer_to_nutrients(10.0, 16.0, 16.0, 8.0)
    assert added.nitrogen_g == pytest.approx(1600.0)
    assert added.phosphorus_g == pytest.approx(1600.0 * DEFAULT_SOIL_PARAMS.p_from_p2o5)
    assert added.potassium_g == pytest.approx(800.0 * DEFAULT_SOIL_PARAMS.k_from_k2o)


def test_nutrient_leaching_increases_with_drainage_and_is_highest_for_nitrogen():
    config = _make_config(soil_type="sandy", area_m2=100.0, initial_moisture_percent=30.0)
    state = initialize_simulation_state(
        config,
        simulated_time=datetime(2026, 10, 24, 12, 0, tzinfo=UTC),
    )
    no_drain = nutrients.step(
        state,
        soil.SoilBalance(soil_water_mm=36.0, drainage_mm=0.0),
        1800.0,
        config=config,
    )
    heavy_drain = nutrients.step(
        state,
        soil.SoilBalance(soil_water_mm=36.0, drainage_mm=20.0),
        1800.0,
        config=config,
    )

    n_loss_ratio = (no_drain.nitrogen_g - heavy_drain.nitrogen_g) / no_drain.nitrogen_g
    p_loss_ratio = (no_drain.phosphorus_g - heavy_drain.phosphorus_g) / no_drain.phosphorus_g
    k_loss_ratio = (no_drain.potassium_g - heavy_drain.potassium_g) / no_drain.potassium_g

    assert n_loss_ratio > k_loss_ratio > p_loss_ratio > 0.0


def test_fertilizer_validation_rejects_sum_over_100_or_invalid_numbers():
    with pytest.raises(ValueError):
        nutrients.fertilizer_to_nutrients(5.0, 50.0, 30.0, 25.0)
    with pytest.raises(ValueError):
        nutrients.fertilizer_to_nutrients(0.0, 16.0, 16.0, 8.0)
    with pytest.raises(ValueError):
        nutrients.fertilizer_to_nutrients(float("nan"), 16.0, 16.0, 8.0)
    with pytest.raises(ValueError):
        nutrients.fertilizer_to_nutrients(5.0, 0.0, 0.0, 0.0)
    with pytest.raises(ValueError):
        nutrients.fertilizer_to_nutrients(True, 16.0, 16.0, 8.0)  # type: ignore[arg-type]


def test_sunny_midday_evapotranspiration_matches_realistic_daily_scale():
    config = _make_config(soil_type="loam", initial_moisture_percent=32.0)
    state = initialize_simulation_state(
        config,
        simulated_time=datetime(2026, 10, 24, 5, 0, tzinfo=UTC),
    )
    sunny_noon = _make_weather(
        temperature_c=32.0,
        air_humidity_percent=49.0,
        light_lux=75_000.0,
        wind_speed_m_s=2.0,
    )
    sunny_night = _make_weather(
        temperature_c=21.0,
        air_humidity_percent=58.0,
        light_lux=0.0,
        wind_speed_m_s=2.0,
    )

    noon_et_mm_h = compute_evapotranspiration_mm(
        state.soil_water_mm, sunny_noon, 3600.0, config=config,
    )
    night_et_mm_h = compute_evapotranspiration_mm(
        state.soil_water_mm, sunny_night, 3600.0, config=config,
    )

    assert 0.35 <= noon_et_mm_h <= 0.65
    assert noon_et_mm_h > night_et_mm_h * 2.5
