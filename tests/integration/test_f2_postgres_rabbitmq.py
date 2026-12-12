"""Integration test for F2 PostgreSQL persistence + RabbitMQ worker routing."""

from __future__ import annotations

import asyncio
import json
import os
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import aio_pika
import pytest
from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry, Resource
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from app.core.messaging import SharedCommandPublisher
from app.features.actions.repository import SqlAlchemyActionRepository
from app.features.actions.schemas import IrrigateActionRequest, IrrigatePayload
from app.features.actions.service import ActionService, BrokerUnavailableError
from farmlab_shared.messaging import CommandPublisher

pytestmark = pytest.mark.integration

CONTRACTS = Path(__file__).resolve().parents[2] / "shared" / "contracts"


def _command_validator() -> Draft202012Validator:
    schemas = [json.loads(path.read_text(encoding="utf-8")) for path in CONTRACTS.glob("*.schema.json")]
    registry = Registry().with_resources(
        (schema["$id"], Resource.from_contents(schema)) for schema in schemas
    )
    schema = json.loads((CONTRACTS / "command.schema.json").read_text(encoding="utf-8"))
    return Draft202012Validator(schema, registry=registry, format_checker=FormatChecker())


def _database_url() -> str:
    return os.getenv(
        "DATABASE_URL",
        "postgresql+psycopg://farmlab:farmlab_dev@127.0.0.1:5432/farmlab",
    )


def _amqp_url() -> str:
    return os.getenv("AMQP_URL", "amqp://farmlab:farmlab_dev@127.0.0.1:5672/")


async def _declare_worker_queue(amqp_url: str, worker_id: str) -> None:
    connection = await aio_pika.connect_robust(amqp_url)
    async with connection:
        channel = await connection.channel()
        exchange = await channel.declare_exchange(
            "farm.commands",
            aio_pika.ExchangeType.DIRECT,
            durable=True,
            auto_delete=False,
        )
        queue = await channel.declare_queue(
            f"farm.commands.{worker_id}",
            durable=True,
            exclusive=False,
            auto_delete=False,
        )
        await queue.bind(exchange, routing_key=worker_id)


async def _delete_worker_queue(amqp_url: str, worker_id: str) -> None:
    connection = await aio_pika.connect_robust(amqp_url)
    async with connection:
        channel = await connection.channel()
        await channel.queue_delete(f"farm.commands.{worker_id}", if_unused=False, if_empty=False)


async def _consume_matching_message(amqp_url: str, worker_id: str, expected_command_id: str) -> dict:
    connection = await aio_pika.connect_robust(amqp_url)
    async with connection:
        channel = await connection.channel()
        queue = await channel.declare_queue(
            f"farm.commands.{worker_id}",
            durable=True,
            exclusive=False,
            auto_delete=False,
        )
        for _ in range(10):
            message = await queue.get(fail=False, timeout=2)
            if message is None:
                await asyncio.sleep(0.1)
                continue
            body = json.loads(message.body)
            if body.get("command_id") == expected_command_id:
                await message.ack()
                return body
            await message.nack(requeue=True)
    raise AssertionError(f"Expected command {expected_command_id} not found in farm.commands.{worker_id}")


@pytest.mark.asyncio
async def test_postgres_and_rabbitmq_action_publish_and_unroutable_handling():
    db_url = _database_url()
    amqp_url = _amqp_url()
    engine = create_engine(db_url, pool_pre_ping=True)
    session_factory = sessionmaker(bind=engine, expire_on_commit=False)

    farm_id = uuid4()
    unbound_farm_id = uuid4()
    sim_id = uuid4()
    unbound_sim_id = uuid4()
    worker_id = f"test_w_{uuid4().hex[:8]}"
    unbound_worker = f"unbound_{uuid4().hex[:8]}"
    cmd_id = uuid4()
    unbound_cmd_id = uuid4()

    farm_cfg = json.dumps(
        {
            "name": "Integration Farm",
            "weather": "sunny",
            "soil": {"type": "loam", "initial_moisture_percent": 30.0},
            "area_m2": 100.0,
            "simulation": {"speed_multiplier": 60, "random_seed": 42},
        }
    )

    await _declare_worker_queue(amqp_url, worker_id)
    shared_publisher = CommandPublisher(amqp_url)

    try:
        with engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO farms (id, name, area_m2, weather, soil_type, initial_moisture_percent, speed_multiplier, random_seed) "
                    "VALUES (:f1, 'Integration Farm 1', 100.0, 'sunny', 'loam', 30.0, 60, 42), "
                    "(:f2, 'Integration Farm 2', 100.0, 'sunny', 'loam', 30.0, 60, 42)"
                ),
                {"f1": farm_id, "f2": unbound_farm_id},
            )
            conn.execute(
                text(
                    "INSERT INTO worker_nodes (id, last_seen_at, last_heartbeat_at) "
                    "VALUES (:w1, now(), now()), (:w2, now(), now())"
                ),
                {"w1": worker_id, "w2": unbound_worker},
            )
            conn.execute(
                text(
                    "INSERT INTO simulation_runs (id, farm_id, worker_id, status, farm_config, initial_simulated_time) "
                    "VALUES (:s1, :f1, :w1, 'RUNNING', CAST(:cfg AS jsonb), :t), "
                    "(:s2, :f2, :w2, 'RUNNING', CAST(:cfg AS jsonb), :t)"
                ),
                {
                    "s1": sim_id,
                    "f1": farm_id,
                    "w1": worker_id,
                    "s2": unbound_sim_id,
                    "f2": unbound_farm_id,
                    "w2": unbound_worker,
                    "cfg": farm_cfg,
                    "t": datetime(2026, 10, 24, 12, 0, tzinfo=UTC),
                },
            )

        service = ActionService(
            repository=SqlAlchemyActionRepository(session_factory),
            publisher=SharedCommandPublisher(shared_publisher),
        )

        # 1. Valid publish -> persisted as queued & delivered to farm.commands.<worker_id>
        req = IrrigateActionRequest(
            command_id=cmd_id,
            type="IRRIGATE",
            payload=IrrigatePayload(water_liters=50.0),
        )
        res = await service.submit_action(simulation_id=sim_id, request=req)
        assert res.status_code == 202
        assert res.command.status == "queued"

        delivered = await _consume_matching_message(amqp_url, worker_id, str(cmd_id))
        _command_validator().validate(delivered)
        assert delivered["payload"] == {"water_liters": 50.0}

        # 2. Idempotent replay -> returns queued without publishing a duplicate message
        replay = await service.submit_action(simulation_id=sim_id, request=req)
        assert replay.status_code == 202
        assert replay.command.status == "queued"

        items, total = await service.list_actions(simulation_id=sim_id)
        assert total == 1
        assert items[0].command_id == cmd_id

        # 3. Unroutable worker queue -> BrokerUnavailableError (503) & failure_source == 'publish'
        unbound_req = IrrigateActionRequest(
            command_id=unbound_cmd_id,
            type="IRRIGATE",
            payload=IrrigatePayload(water_liters=25.0),
        )
        with pytest.raises(BrokerUnavailableError) as failure:
            await service.submit_action(simulation_id=unbound_sim_id, request=unbound_req)
        assert failure.value.code == "COMMAND_UNROUTABLE"

        with engine.connect() as conn:
            row = conn.execute(
                text("SELECT status, failure_source FROM simulation_commands WHERE command_id = :cid"),
                {"cid": unbound_cmd_id},
            ).mappings().one()
            assert row["status"] == "failed"
            assert row["failure_source"] == "publish"
    finally:
        await shared_publisher.close()
        with engine.begin() as conn:
            conn.execute(
                text("DELETE FROM simulation_commands WHERE simulation_id IN (:s1, :s2)"),
                {"s1": sim_id, "s2": unbound_sim_id},
            )
            conn.execute(
                text("DELETE FROM simulation_runs WHERE id IN (:s1, :s2)"),
                {"s1": sim_id, "s2": unbound_sim_id},
            )
            conn.execute(
                text("DELETE FROM worker_nodes WHERE id IN (:w1, :w2)"),
                {"w1": worker_id, "w2": unbound_worker},
            )
            conn.execute(
                text("DELETE FROM farms WHERE id IN (:f1, :f2)"),
                {"f1": farm_id, "f2": unbound_farm_id},
            )
        engine.dispose()
        await _delete_worker_queue(amqp_url, worker_id)
