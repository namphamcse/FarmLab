"""Lab endpoints for 100-farm burst (T1), worker failover view (T2), and broker backlog (T9)."""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import os
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from app.core.config import get_settings
from app.core.database import get_session_factory, session_scope
from app.features.farms.repository import delete_farms_cascade
from app.features.runs.scheduler import query_online_worker_loads
from farmlab_shared.db.models.command import SimulationCommand
from farmlab_shared.db.models.farm import Farm, farm_to_config
from farmlab_shared.db.models.runs import SimulationRun, WorkerNode
from farmlab_shared.db.repositories import RunRepository
from farmlab_shared.messaging import CommandPublisher, PublishError, utc_now_iso

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/lab", tags=["lab"])

SOIL_TYPES = ("sandy", "loam", "clay")
WEATHER_PRESETS = ("sunny", "cloudy", "rainy", "storm")


class BurstRequest(BaseModel):
    count: int = Field(default=100, ge=1, le=200)
    speed_multiplier: Literal[1, 60, 360] = 60
    prefix: str = Field(default="Lab Burst", min_length=1, max_length=60)


def _fetch_rabbitmq_snapshot(
    queue_name: str = "farm.events.persist",
) -> tuple[dict[str, Any], dict[str, bool]]:
    """Fetch persist queue backlog stats and live worker command queue connections."""
    mgmt_url = os.getenv("RABBITMQ_MGMT_URL", "").strip().rstrip("/")
    empty_broker: dict[str, Any] = {
        "reachable": False,
        "queue": queue_name,
        "messages": 0,
        "messages_ready": 0,
        "messages_unacknowledged": 0,
        "consumers": 0,
    }
    if not mgmt_url:
        return {**empty_broker, "note": "RABBITMQ_MGMT_URL not configured"}, {}
    user = os.getenv("RABBITMQ_MGMT_USER", "farmlab")
    password = os.getenv("RABBITMQ_MGMT_PASS", "farmlab_dev")
    vhost = os.getenv("RABBITMQ_VHOST", "/")
    vhost_enc = urllib.parse.quote(vhost, safe="")
    url = f"{mgmt_url}/api/queues/{vhost_enc}"
    token = base64.b64encode(f"{user}:{password}".encode("utf-8")).decode("ascii")
    req = urllib.request.Request(url, headers={"Authorization": f"Basic {token}"})
    try:
        with urllib.request.urlopen(req, timeout=2.5) as resp:
            queues = json.loads(resp.read().decode("utf-8"))
        broker_stats = {**empty_broker, "reachable": True}
        worker_connected: dict[str, bool] = {}
        cmd_prefix = "farm.commands."
        if isinstance(queues, list):
            for q in queues:
                if not isinstance(q, dict):
                    continue
                q_name = str(q.get("name", ""))
                if q_name == queue_name:
                    broker_stats = {
                        "reachable": True,
                        "queue": queue_name,
                        "messages": int(q.get("messages", 0)),
                        "messages_ready": int(q.get("messages_ready", 0)),
                        "messages_unacknowledged": int(q.get("messages_unacknowledged", 0)),
                        "consumers": int(q.get("consumers", 0)),
                    }
                elif q_name.startswith(cmd_prefix):
                    worker_id = q_name[len(cmd_prefix):]
                    worker_connected[worker_id] = int(q.get("consumers", 0)) > 0
        return broker_stats, worker_connected
    except Exception as exc:
        return {**empty_broker, "note": str(exc)}, {}


def _get_publisher(request: Request) -> CommandPublisher:
    publisher: CommandPublisher | None = getattr(request.app.state, "command_publisher", None)
    if publisher is None:
        raise HTTPException(status_code=503, detail="Command publisher is not initialized")
    return publisher


def _query_overview_sync(offline_threshold_seconds: int) -> dict[str, Any]:
    broker, broker_worker_connected = _fetch_rabbitmq_snapshot("farm.events.persist")
    consumer_paused = bool(broker.get("reachable")) and int(broker.get("consumers", 0)) == 0

    factory = get_session_factory()
    cutoff = datetime.now(timezone.utc) - timedelta(seconds=offline_threshold_seconds)

    with session_scope(factory) as session:
        workers_rows = session.execute(
            select(WorkerNode).order_by(WorkerNode.id.asc())
        ).scalars().all()

        active_counts_rows = session.execute(
            select(SimulationRun.worker_id, func.count(SimulationRun.id))
            .where(SimulationRun.status.in_(("RUNNING", "PAUSED", "READY")), SimulationRun.worker_id.is_not(None))
            .group_by(SimulationRun.worker_id)
        ).all()
        active_by_worker = {str(wid): int(cnt) for wid, cnt in active_counts_rows}

        workers = []
        for w in workers_rows:
            db_online = w.last_seen_at is not None and w.last_seen_at >= cutoff
            broker_connected = broker_worker_connected.get(w.id, False)
            online = db_online or (consumer_paused and broker_connected)
            workers.append(
                {
                    "worker_id": w.id,
                    "online": online,
                    "broker_connected": broker_connected,
                    "heartbeat_stale": not db_online,
                    "last_seen_at": w.last_seen_at.isoformat() if w.last_seen_at else None,
                    "active_run_count": active_by_worker.get(w.id, 0),
                }
            )

        status_rows = session.execute(
            select(SimulationRun.status, func.count(SimulationRun.id)).group_by(SimulationRun.status)
        ).all()
        status_map = {str(s): int(c) for s, c in status_rows}
        worker_lost_count = int(
            session.execute(
                select(func.count(SimulationRun.id)).where(
                    SimulationRun.status == "STOPPED",
                    SimulationRun.stop_reason == "worker_lost",
                )
            ).scalar_one()
        )
        total_farms = int(session.execute(select(func.count(Farm.id))).scalar_one())

        # Recent worker_lost runs paired with any active replacement run on the same farm
        lost_runs = session.execute(
            select(SimulationRun)
            .where(
                SimulationRun.status == "STOPPED",
                SimulationRun.stop_reason == "worker_lost",
            )
            .order_by(SimulationRun.stopped_at.desc())
            .limit(15)
        ).scalars().all()

        farm_ids = list({r.farm_id for r in lost_runs})
        replacements_by_farm: dict[uuid.UUID, SimulationRun] = {}
        if farm_ids:
            open_runs = session.execute(
                select(SimulationRun)
                .where(
                    SimulationRun.farm_id.in_(farm_ids),
                    SimulationRun.status != "STOPPED",
                )
            ).scalars().all()
            for r in open_runs:
                replacements_by_farm[r.farm_id] = r

        recent_failovers = []
        for lost in lost_runs:
            rep = replacements_by_farm.get(lost.farm_id)
            recent_failovers.append(
                {
                    "farm_id": str(lost.farm_id),
                    "old_simulation_id": str(lost.id),
                    "old_worker_id": lost.worker_id,
                    "stopped_at": lost.stopped_at.isoformat() if lost.stopped_at else None,
                    "new_simulation_id": str(rep.id) if rep else None,
                    "new_worker_id": rep.worker_id if rep else None,
                    "new_status": rep.status if rep else None,
                }
            )

    return {
        "workers": workers,
        "counts": {
            "total_farms": total_farms,
            "running": status_map.get("RUNNING", 0),
            "paused": status_map.get("PAUSED", 0),
            "ready": status_map.get("READY", 0),
            "stopped": status_map.get("STOPPED", 0),
            "stopped_worker_lost": worker_lost_count,
        },
        "recent_failovers": recent_failovers,
        "broker": broker,
    }


@router.get("/overview")
async def get_lab_overview() -> dict[str, Any]:
    settings = get_settings()
    return await asyncio.to_thread(
        _query_overview_sync,
        settings.worker_offline_threshold_seconds,
    )


def _create_burst_tx(
    *,
    count: int,
    speed_multiplier: int,
    prefix: str,
    offline_threshold_seconds: int,
) -> list[tuple[str, dict[str, Any]]]:
    factory = get_session_factory()
    dispatches: list[tuple[str, dict[str, Any]]] = []
    now_dt = datetime.now(timezone.utc)
    sim_time_iso = now_dt.isoformat().replace("+00:00", "Z")
    batch_tag = uuid.uuid4().hex[:4]

    with session_scope(factory) as session:
        RunRepository.acquire_assignment_lock(session)
        candidates = query_online_worker_loads(
            session,
            offline_threshold_seconds=offline_threshold_seconds,
        )
        if not candidates:
            raise ValueError("No online workers available to receive burst simulations.")

        # Local mutable loads so we balance all N runs evenly in one DB transaction
        loads = [[c.worker_id, c.active_run_count] for c in candidates]
        for idx in range(count):
            loads.sort(key=lambda item: (item[1], item[0]))
            target_worker = str(loads[0][0])
            loads[0][1] = int(loads[0][1]) + 1

            farm_id = uuid.uuid4()
            sim_id = uuid.uuid4()
            cmd_id = uuid.uuid4()

            farm = Farm(
                id=farm_id,
                name=f"{prefix} {batch_tag}-{idx + 1:03d}",
                area_m2=100.0 + (idx % 5) * 20.0,
                weather=WEATHER_PRESETS[idx % len(WEATHER_PRESETS)],
                soil_type=SOIL_TYPES[idx % len(SOIL_TYPES)],
                initial_moisture_percent=22.0 + float(idx % 12),
                speed_multiplier=speed_multiplier,
                random_seed=1000 + idx,
            )
            session.add(farm)
            session.flush()

            cfg = farm_to_config(farm)
            run = SimulationRun(
                id=sim_id,
                farm_id=farm_id,
                worker_id=target_worker,
                status="READY",
                farm_config=cfg,
                initial_simulated_time=now_dt,
                pending_command_id=None,
            )
            session.add(run)
            session.flush()

            payload = {
                "farm_id": str(farm_id),
                "simulated_time": sim_time_iso,
                "farm_config": cfg,
            }
            cmd = SimulationCommand(
                command_id=cmd_id,
                simulation_id=sim_id,
                type="SIMULATION_START",
                payload=payload,
                status="queued",
            )
            session.add(cmd)
            session.flush()

            run.pending_command_id = cmd_id
            session.flush()

            envelope = {
                "command_id": str(cmd_id),
                "simulation_id": str(sim_id),
                "type": "SIMULATION_START",
                "payload": payload,
                "created_at": utc_now_iso(),
            }
            dispatches.append((target_worker, envelope))

    return dispatches


@router.post("/burst", status_code=202)
async def start_burst(body: BurstRequest, request: Request) -> dict[str, Any]:
    publisher = _get_publisher(request)
    settings = get_settings()
    try:
        dispatches = await asyncio.to_thread(
            _create_burst_tx,
            count=body.count,
            speed_multiplier=body.speed_multiplier,
            prefix=body.prefix,
            offline_threshold_seconds=settings.worker_offline_threshold_seconds,
        )
    except ValueError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    published = 0
    failed = 0
    per_worker: dict[str, int] = {}
    for worker_id, envelope in dispatches:
        try:
            await publisher.publish_command(worker_id=worker_id, command=envelope)
            published += 1
            per_worker[worker_id] = per_worker.get(worker_id, 0) + 1
        except PublishError as exc:
            logger.warning("Burst publish failed for %s: %s", envelope["simulation_id"], exc)
            failed += 1

    return {
        "requested": body.count,
        "published": published,
        "failed": failed,
        "per_worker": per_worker,
    }


def _create_stop_all_tx() -> list[tuple[str, dict[str, Any]]]:
    factory = get_session_factory()
    dispatches: list[tuple[str, dict[str, Any]]] = []
    with session_scope(factory) as session:
        open_runs = session.execute(
            select(SimulationRun).where(
                SimulationRun.status.in_(("RUNNING", "PAUSED")),
                SimulationRun.worker_id.is_not(None),
            )
        ).scalars().all()
        for run in open_runs:
            cmd_id = uuid.uuid4()
            cmd = SimulationCommand(
                command_id=cmd_id,
                simulation_id=run.id,
                type="SIMULATION_STOP",
                payload={},
                status="queued",
            )
            session.add(cmd)
            session.flush()
            run.pending_command_id = cmd_id
            session.flush()
            envelope = {
                "command_id": str(cmd_id),
                "simulation_id": str(run.id),
                "type": "SIMULATION_STOP",
                "payload": {},
                "created_at": utc_now_iso(),
            }
            dispatches.append((str(run.worker_id), envelope))
    return dispatches


@router.post("/stop-all", status_code=202)
async def stop_all_runs(request: Request) -> dict[str, Any]:
    publisher = _get_publisher(request)
    dispatches = await asyncio.to_thread(_create_stop_all_tx)
    published = 0
    failed = 0
    for worker_id, envelope in dispatches:
        try:
            await publisher.publish_command(worker_id=worker_id, command=envelope)
            published += 1
        except PublishError as exc:
            logger.warning("Stop-all publish failed for %s: %s", envelope["simulation_id"], exc)
            failed += 1
    return {"targeted": len(dispatches), "published": published, "failed": failed}


class CleanupBurstRequest(BaseModel):
    prefix: str = Field(default="Lab Burst", min_length=1, max_length=60)


def _find_burst_farms_and_stop_dispatches_tx(
    prefix: str,
) -> tuple[list[uuid.UUID], list[tuple[str, dict[str, Any]]]]:
    factory = get_session_factory()
    dispatches: list[tuple[str, dict[str, Any]]] = []
    like_pattern = f"{prefix}%"
    with session_scope(factory) as session:
        farm_ids = list(
            session.execute(
                select(Farm.id).where(Farm.name.like(like_pattern))
            ).scalars().all()
        )
        if not farm_ids:
            return [], []

        open_runs = session.execute(
            select(SimulationRun).where(
                SimulationRun.farm_id.in_(farm_ids),
                SimulationRun.status.in_(("RUNNING", "PAUSED")),
                SimulationRun.worker_id.is_not(None),
            )
        ).scalars().all()
        for run in open_runs:
            cmd_id = uuid.uuid4()
            envelope = {
                "command_id": str(cmd_id),
                "simulation_id": str(run.id),
                "type": "SIMULATION_STOP",
                "payload": {},
                "created_at": utc_now_iso(),
            }
            dispatches.append((str(run.worker_id), envelope))
    return farm_ids, dispatches


def _delete_farms_tx(farm_ids: list[uuid.UUID]) -> int:
    factory = get_session_factory()
    with session_scope(factory) as session:
        return delete_farms_cascade(session, farm_ids)


@router.post("/cleanup-burst")
async def cleanup_burst_farms(
    request: Request,
    body: CleanupBurstRequest | None = None,
) -> dict[str, Any]:
    prefix = (body.prefix if body is not None else "Lab Burst").strip()
    publisher = _get_publisher(request)
    farm_ids, stop_dispatches = await asyncio.to_thread(
        _find_burst_farms_and_stop_dispatches_tx, prefix
    )
    stopped = 0
    for worker_id, envelope in stop_dispatches:
        try:
            await publisher.publish_command(worker_id=worker_id, command=envelope)
            stopped += 1
        except PublishError as exc:
            logger.warning(
                "Cleanup STOP publish failed for %s: %s", envelope["simulation_id"], exc
            )
    deleted = await asyncio.to_thread(_delete_farms_tx, farm_ids) if farm_ids else 0
    return {
        "prefix": prefix,
        "deleted_farms": deleted,
        "stopped_runs": stopped,
    }
