"""Pytest sys.path bootstrap so shared packages and services resolve cleanly."""

from __future__ import annotations

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]

EXTRA_PATHS = [
    REPO_ROOT / "shared" / "python",
    REPO_ROOT / "apps" / "api",
    REPO_ROOT / "services" / "simulation-worker",
    REPO_ROOT / "services" / "telemetry-consumer",
]

for candidate in reversed(EXTRA_PATHS):
    path_str = str(candidate)
    if path_str not in sys.path:
        sys.path.insert(0, path_str)
