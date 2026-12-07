"""Initialize the full FarmLab RabbitMQ topology with retry/backoff."""

from __future__ import annotations

import argparse
import asyncio
import logging
import os

from farmlab_shared.messaging.publisher import connect_with_retry
from farmlab_shared.messaging.topology import declare_all

logging.basicConfig(level=logging.INFO, format="[%(levelname)s] %(message)s")


async def main(worker_ids: list[str]) -> None:
    rabbitmq_url = os.environ["AMQP_URL"]
    connection = await connect_with_retry(rabbitmq_url, max_attempts=10, initial_delay=1.0, max_delay=10.0)

    async with connection:
        channel = await connection.channel()
        topology = await declare_all(channel, worker_ids=worker_ids)

        print(f"[OK] Exchange (direct): {topology.commands_exchange.name}")
        print(f"[OK] Exchange (topic):  {topology.events_exchange.name}")
        print(f"[OK] Exchange (fanout): {topology.realtime_exchange.name}")
        print(f"[OK] Queue (events):    {topology.events_persist_queue.name}")

        for worker_id, queue in topology.worker_queues.items():
            print(f"[OK] Queue (worker):    {queue.name} (routing_key={worker_id})")

        print("[SUCCESS] Full RabbitMQ topology initialized")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Initialize FarmLab RabbitMQ topology.")
    parser.add_argument(
        "--workers",
        nargs="+",
        default=["worker_01", "worker_02"],
        help="Worker IDs whose command queues should be pre-declared.",
    )
    args = parser.parse_args()
    asyncio.run(main(args.workers))
