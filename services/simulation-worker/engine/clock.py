"""Convert elapsed real seconds to simulated seconds."""

from math import isfinite


def advance(real_delta_seconds: float, speed_multiplier: float) -> float:
    if not isfinite(real_delta_seconds) or real_delta_seconds < 0:
        raise ValueError("real_delta_seconds must be finite and non-negative")
    if isinstance(speed_multiplier, bool) or speed_multiplier not in (1, 60, 360):
        raise ValueError("speed_multiplier must be 1, 60 or 360")
    elapsed = real_delta_seconds * speed_multiplier
    if not isfinite(elapsed):
        raise ValueError("simulated elapsed seconds must be finite")
    return elapsed
