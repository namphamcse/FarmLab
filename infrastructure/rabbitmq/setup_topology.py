
"""Initialize FarmLab command routing for development."""

import argparse
import asyncio
import os

import aio_pika

from farmlab_shared.messaging.topology import (
    declare_commands_exchange,
    declare_worker_queue,
)


async def main(worker_ids: list[str]):
    # Read the broker connection URL from the environment.

    rabbitmq_url = os.environ["AMQP_URL"]
    connection = await aio_pika.connect_robust(rabbitmq_url)

    async with connection:
        channel = await connection.channel()

        exchange = await declare_commands_exchange(channel)

        print(f"[OK] Exchange: {exchange.name}")

        for worker_id in worker_ids:
            queue = await declare_worker_queue(
                channel,
                worker_id,
            )

            print(f"[OK] Queue: {queue.name}")
            print(f"[OK] Routing key: {worker_id}")

        print("[SUCCESS] Command topology initialized")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--workers",
        nargs="+",
        default=["worker_01", "worker_02"],
    )

    args = parser.parse_args()

    asyncio.run(main(args.workers))
