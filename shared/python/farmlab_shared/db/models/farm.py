"""Re-export F1's canonical Farm ORM model and provide snapshot serialization for F3."""

from __future__ import annotations

from typing import Any

from farmlab_shared.db.farms import Farm

__all__ = ["Farm", "farm_to_config"]


def farm_to_config(farm: Farm) -> dict[str, Any]:
    """Convert an F1 ``Farm`` ORM instance into the nested ``farm-config.schema.json`` dict."""

    return {
        "name": farm.name,
        "weather": farm.weather,
        "soil": {
            "type": farm.soil_type,
            "initial_moisture_percent": float(farm.initial_moisture_percent),
        },
        "area_m2": float(farm.area_m2),
        "simulation": {
            "speed_multiplier": int(farm.speed_multiplier),
            "random_seed": int(farm.random_seed),
        },
    }
