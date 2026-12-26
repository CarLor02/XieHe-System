"""Kafka entrypoint for asynchronous imaging AI tasks."""

from __future__ import annotations

import asyncio
import signal

from app.contexts.imaging.application import AiTaskProcessor
from app.contexts.imaging.infrastructure.ai import (
    AiModelClient,
    AiTaskHttpModelGateway,
)
from app.contexts.imaging.infrastructure.persistence.repositories import (
    SqlAlchemyAiTaskExecutionRepository,
)
from app.core.config import settings
from app.shared.logging import LogLevel, logger
from app.shared.mq.kafka import KafkaConsumer, KafkaSubscriber
from app.shared.mq.subscriber import ReceivedMessage, SubscriberDecision
from app.shared.storage import storage_clients


class AiTaskMessageHandler:
    """Translate transport messages into application-level processing outcomes."""

    def __init__(self, processor: AiTaskProcessor) -> None:
        self._processor = processor

    async def __call__(self, message: ReceivedMessage) -> SubscriberDecision:
        outcome = await self._processor.process(dict(message.payload))
        if outcome == "retry":
            return SubscriberDecision.RETRY
        return SubscriberDecision.ACK


async def _run_subscriber(index: int) -> None:
    model = AiTaskHttpModelGateway(AiModelClient())
    processor = AiTaskProcessor(
        SqlAlchemyAiTaskExecutionRepository(),
        model,
        max_retries=settings.AI_MODEL_MAX_RETRIES,
    )
    subscriber = KafkaSubscriber(
        KafkaConsumer(
            topics=[settings.AI_TASK_KAFKA_TOPIC],
            bootstrap_servers=settings.KAFKA_BOOTSTRAP_SERVERS,
            group_id=settings.AI_TASK_KAFKA_GROUP_ID,
            client_id=f"medical-image-ai-worker-{index}",
        )
    )
    try:
        await subscriber.run(AiTaskMessageHandler(processor))
        raise RuntimeError("AI 任务订阅意外结束")
    finally:
        await subscriber.stop()
        await model.stop()


async def run_worker() -> None:
    async with storage_clients.open(images=False, ai=True):
        await _run_worker()


async def _run_worker() -> None:
    concurrency = max(1, settings.AI_WORKER_CONCURRENCY)
    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()
    for signal_name in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(signal_name, stop_event.set)
    logger.emit_event(
        LogLevel.INFO,
        message=f"AI Worker 启动，消费者并发数: {concurrency}",
    )
    # 宿主机重启时 Kafka 可能晚于 Worker 就绪。任一订阅退出都要让进程失败，
    # 由容器重启策略重新建组，避免进程存活但已无人消费。
    async with asyncio.TaskGroup() as group:
        tasks = [group.create_task(_run_subscriber(i)) for i in range(concurrency)]
        await stop_event.wait()
        for task in tasks:
            task.cancel()


def main() -> None:
    logger.service = "ai-worker"
    asyncio.run(run_worker())
