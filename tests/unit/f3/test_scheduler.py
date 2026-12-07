"""Unit tests for F3 Worker Assignment Scheduler load balancing & tie-breaking."""

from __future__ import annotations

from app.features.runs.scheduler import pick_worker
from farmlab_shared.db.repositories import WorkerLoadCandidate


def test_pick_worker_returns_none_when_no_online_workers() -> None:
    assert pick_worker([]) is None


def test_pick_worker_selects_lowest_active_load() -> None:
    candidates = [
        WorkerLoadCandidate(worker_id="worker_01", active_run_count=2),
        WorkerLoadCandidate(worker_id="worker_02", active_run_count=1),
        WorkerLoadCandidate(worker_id="worker_03", active_run_count=3),
    ]
    assert pick_worker(candidates) == "worker_02"


def test_pick_worker_tie_breaks_by_worker_id_ascending() -> None:
    candidates = [
        WorkerLoadCandidate(worker_id="worker_03", active_run_count=1),
        WorkerLoadCandidate(worker_id="worker_02", active_run_count=1),
        WorkerLoadCandidate(worker_id="worker_01", active_run_count=1),
    ]
    assert pick_worker(candidates) == "worker_01"
