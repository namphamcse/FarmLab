
"""Shared RabbitMQ command topology for FarmLab."""

import aio_pika


COMMANDS_EXCHANGE = "farm.commands"


def get_command_queue_name(worker_id: str) -> str:
    """Generate a dedicated queue name for each Worker."""
    
    return f"farm.commands.{worker_id}"


async def declare_commands_exchange(channel):
    """Declare the durable direct command exchange."""

    return await channel.declare_exchange(
        COMMANDS_EXCHANGE,
        aio_pika.ExchangeType.DIRECT,
        durable=True,
        auto_delete=False,
    )


async def declare_worker_queue(channel, worker_id: str):
    """Declare and bind the command queue of a Worker."""

    exchange = await declare_commands_exchange(channel)

    queue = await channel.declare_queue(
        get_command_queue_name(worker_id),
        durable=True,
        exclusive=False,
        auto_delete=False,
    )

    await queue.bind(
        exchange,
        routing_key=worker_id,
    )

    return queue
