
"""Integration smoke test for FarmLab command routing.

Run only in a development environment with empty command queues
and no active Worker consumers.
"""

import asyncio
import json
import os
from pathlib import Path
from uuid import uuid4

import aio_pika

from farmlab_shared.messaging.topology import (
    declare_commands_exchange,
    declare_worker_queue,
)


SAMPLE_PATH = Path(
    "/shared/contracts/examples/simulation-start.json"
)

WORKER_IDS = ["worker_01", "worker_02"]


async def check_empty(queue):
    """Fail if the queue contains messages or active consumers."""

    state = await queue.declare()

    if state.message_count or state.consumer_count:
        raise RuntimeError(
            f"Queue {queue.name} is not idle: "
            f"{state.message_count} messages, "
            f"{state.consumer_count} consumers"
        )


async def test_routing(exchange, queues, target_worker):
    """Publish a Start command and verify its destination."""

    print(f"\n[TEST] Routing to {target_worker}")

    # Ensure that no existing business messages are affected.
    for queue in queues.values():
        await check_empty(queue)

    # Reuse the official sample with unique test identifiers.
    payload = json.loads(
        SAMPLE_PATH.read_text(encoding="utf-8")
    )

    payload["command_id"] = str(uuid4())
    payload["simulation_id"] = str(uuid4())

    # Publish a persistent JSON message.
    await exchange.publish(
        aio_pika.Message(
            body=json.dumps(payload).encode("utf-8"),
            content_type="application/json",
            delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
            message_id=payload["command_id"],
        ),
        routing_key=target_worker,
        mandatory=True,
    )

    print("[OK] Message published")

    # Verify that the other queue remains empty.
    for worker_id, queue in queues.items():
        if worker_id != target_worker:
            state = await queue.declare()

            if state.message_count != 0:
                raise AssertionError(
                    f"Unexpected message in {queue.name}"
                )

            print(f"[PASS] {queue.name}: 0 messages")

    # Retrieve the message from the expected queue.
    message = await queues[target_worker].get(
        fail=False,
        timeout=5,
    )

    if message is None:
        raise AssertionError("Expected message was not found")

    try:
        received = json.loads(message.body)

        if received != payload:
            raise AssertionError("Unexpected message payload")

        # Remove only the test message after verification.
        await message.ack()

    except Exception:
        if not message.processed:
            await message.nack(requeue=True)
        raise

    print(f"[PASS] Correct message in {queues[target_worker].name}")
    print("[PASS] SIMULATION_START payload matches")
    print("[OK] Test message removed")


async def main():
    connection = await aio_pika.connect_robust(
        os.environ["AMQP_URL"]
    )

    async with connection:
        channel = await connection.channel(
            publisher_confirms=True,
            on_return_raises=True,
        )

        exchange = await declare_commands_exchange(channel)

        queues = {}

        for worker_id in WORKER_IDS:
            queues[worker_id] = await declare_worker_queue(
                channel,
                worker_id,
            )

        # Test routing in both directions.
        for worker_id in WORKER_IDS:
            await test_routing(
                exchange,
                queues,
                worker_id,
            )

        # Verify that all test messages were removed.
        for queue in queues.values():
            await check_empty(queue)

        print("\n[SUCCESS] All routing tests passed")


if __name__ == "__main__":
    asyncio.run(main())
