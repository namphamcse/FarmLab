"""Pytest sys.path bootstrap so shared packages and services resolve without collisions."""

from __future__ import annotations

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]

# Keep primary packages ahead in deterministic priority order:
# shared/python -> apps/api -> services/simulation-worker
PRIORITY_PATHS = [
    REPO_ROOT / "shared" / "python",
    REPO_ROOT / "apps" / "api",
    REPO_ROOT / "services" / "simulation-worker",
]

for candidate in reversed(PRIORITY_PATHS):
    path_str = str(candidate)
    if path_str in sys.path:
        sys.path.remove(path_str)
    sys.path.insert(0, path_str)

# Append telemetry-consumer at the end so its top-level modules never shadow
# packages inside apps/api or services/simulation-worker (e.g. `config`).
CONSUMER_PATH = str(REPO_ROOT / "services" / "telemetry-consumer")
if CONSUMER_PATH in sys.path:
    sys.path.remove(CONSUMER_PATH)
sys.path.append(CONSUMER_PATH)
