from datetime import UTC, datetime
from random import Random

import pytest

from engine.clock import advance
from engine.core import NutrientStock, SimulationState
from engine.weather import step


@pytest.mark.parametrize("speed", [1, 60, 360])
def test_clock_speed(speed):
    assert advance(1.5, speed) == 1.5 * speed


def test_seeded_weather_night_boundary_and_presets():
    state = SimulationState(
        datetime(2026, 10, 24, 5, 59, tzinfo=UTC), "sunny", 60, NutrientStock(1, 2, 3),
    )
    assert step(state, 60, rng=Random(42)).light_lux == 0
    assert step(state, 120, rng=Random(42)).light_lux > 0
    rain = state.with_updates(weather_preset="rainy")
    storm = state.with_updates(weather_preset="storm")
    first, second = Random(42), Random(42)
    assert [step(rain, t, rng=first) for t in (60, 120)] == [
        step(rain, t, rng=second) for t in (60, 120)
    ]
    assert step(state, 120, rng=Random(42)).rainfall_mm_h == 0
    assert step(storm, 120, rng=Random(42)).rainfall_mm_h > step(rain, 120, rng=Random(42)).rainfall_mm_h
