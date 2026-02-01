# app/messaging/consumers/kafka.py
"""
Kafka message consumer implementation.
"""

import asyncio
import json
from typing import List, Optional, Set

from aiokafka import AIOKafkaConsumer
from aiokafka.errors import KafkaError

from app.core.custom_logger import get_logger
from app.core.settings_factory import get_settings
from app.messaging.consumers.base import ConsumedMessage, MessageConsumer

logger = get_logger(__name__)


class KafkaConsumer(MessageConsumer):
    """
    Kafka consumer using aiokafka.

    Subscribes to topics and processes messages from Kafka.
    """

    def __init__(
        self,
        name: str = "kafka_consumer",
        group_id: Optional[str] = None,
        auto_offset_reset: str = "earliest",
        enable_auto_commit: bool = False,
    ):
        super().__init__(name)
        settings = get_settings()

        self._bootstrap_servers = settings.kafka_bootstrap_servers
        self._group_id = group_id or f"{settings.kafka_client_id}_{name}"
        self._auto_offset_reset = auto_offset_reset
        self._enable_auto_commit = enable_auto_commit

        self._consumer: Optional[AIOKafkaConsumer] = None
        self._subscribed_topics: Set[str] = set()

    def _normalize_topic(self, topic: str) -> str:
        """Convert topic name to Kafka format (dots to underscores)."""
        return topic.replace(".", "_")

    async def connect(self) -> None:
        """Connect to Kafka."""
        # Note: Actual connection happens on subscribe/start
        logger.info(f"Kafka consumer '{self.name}' initialized")

    async def disconnect(self) -> None:
        """Disconnect from Kafka."""
        if self._consumer:
            await self._consumer.stop()
            self._consumer = None
        logger.info(f"Kafka consumer '{self.name}' disconnected")

    async def subscribe(self, topics: List[str]) -> None:
        """
        Subscribe to topics.

        Args:
            topics: List of topic names
        """
        # Normalize topic names for Kafka
        kafka_topics = [self._normalize_topic(t) for t in topics]
        self._subscribed_topics.update(topics)

        # Create or update consumer with topics
        if self._consumer:
            await self._consumer.stop()

        self._consumer = AIOKafkaConsumer(
            *kafka_topics,
            bootstrap_servers=self._bootstrap_servers,
            group_id=self._group_id,
            auto_offset_reset=self._auto_offset_reset,
            enable_auto_commit=self._enable_auto_commit,
            value_deserializer=lambda m: m,  # We'll deserialize manually
        )

        await self._consumer.start()
        logger.info(f"Subscribed to Kafka topics: {kafka_topics}")

    async def _consume_loop(self) -> None:
        """Main consumption loop."""
        if not self._consumer:
            raise RuntimeError("Consumer not connected")

        logger.info(f"Starting Kafka consumption loop for '{self.name}'")

        try:
            async for message in self._consumer:
                if not self._running:
                    break

                try:
                    await self._process_message(message)
                except Exception as e:
                    logger.error(f"Error processing message: {e}", exc_info=True)

        except KafkaError as e:
            logger.error(f"Kafka error in consumer loop: {e}")
            raise

    async def _process_message(self, message) -> None:
        """Process a single Kafka message."""
        try:
            # Decode and parse message
            body = message.value.decode("utf-8")
            data = json.loads(body)

            # Convert Kafka topic back to dot notation
            topic = message.topic.replace("_", ".")

            # Create ConsumedMessage
            consumed = ConsumedMessage.from_dict(
                data,
                topic=topic,
                raw_body=message.value,
                partition=message.partition,
                offset=message.offset,
            )

            # Extract tenant_id from key if present
            if message.key:
                try:
                    consumed.tenant_id = int(message.key.decode("utf-8"))
                except (ValueError, AttributeError):
                    pass

            # Dispatch to handlers
            success = await self.dispatch_message(consumed)

            if success:
                # Commit offset on success
                await self._consumer.commit()
            else:
                logger.warning(
                    f"Message not processed: topic={topic}, "
                    f"partition={message.partition}, offset={message.offset}"
                )
                # Still commit to avoid reprocessing indefinitely
                # Failed messages should be sent to a dead letter topic
                await self._send_to_dead_letter(message, "No handler succeeded")
                await self._consumer.commit()

        except json.JSONDecodeError as e:
            logger.error(f"Invalid JSON in Kafka message: {e}")
            await self._send_to_dead_letter(message, f"JSON decode error: {e}")
            await self._consumer.commit()

        except Exception as e:
            logger.error(f"Error processing Kafka message: {e}", exc_info=True)
            # Don't commit - will be reprocessed on restart
            raise

    async def _send_to_dead_letter(self, message, error: str) -> None:
        """Send failed message to dead letter topic."""
        try:
            from aiokafka import AIOKafkaProducer

            producer = AIOKafkaProducer(
                bootstrap_servers=self._bootstrap_servers,
            )
            await producer.start()

            try:
                dead_letter_topic = f"{message.topic}_dlq"
                await producer.send(
                    dead_letter_topic,
                    value=message.value,
                    key=message.key,
                    headers=[
                        ("x-death-reason", error.encode("utf-8")),
                        ("x-original-topic", message.topic.encode("utf-8")),
                        ("x-original-partition", str(message.partition).encode("utf-8")),
                        ("x-original-offset", str(message.offset).encode("utf-8")),
                    ],
                )
                logger.info(f"Sent message to dead letter topic: {dead_letter_topic}")
            finally:
                await producer.stop()

        except Exception as e:
            logger.error(f"Failed to send to dead letter topic: {e}")

    async def seek_to_beginning(self, topic: Optional[str] = None) -> None:
        """
        Seek to the beginning of topic(s).

        Args:
            topic: Specific topic to seek, or None for all subscribed topics
        """
        if not self._consumer:
            raise RuntimeError("Consumer not connected")

        partitions = self._consumer.assignment()
        if topic:
            kafka_topic = self._normalize_topic(topic)
            partitions = [p for p in partitions if p.topic == kafka_topic]

        await self._consumer.seek_to_beginning(*partitions)
        logger.info(f"Seeked to beginning of {len(partitions)} partitions")

    async def seek_to_end(self, topic: Optional[str] = None) -> None:
        """
        Seek to the end of topic(s).

        Args:
            topic: Specific topic to seek, or None for all subscribed topics
        """
        if not self._consumer:
            raise RuntimeError("Consumer not connected")

        partitions = self._consumer.assignment()
        if topic:
            kafka_topic = self._normalize_topic(topic)
            partitions = [p for p in partitions if p.topic == kafka_topic]

        await self._consumer.seek_to_end(*partitions)
        logger.info(f"Seeked to end of {len(partitions)} partitions")

    async def get_offsets(self) -> dict:
        """Get current consumer offsets."""
        if not self._consumer:
            return {}

        offsets = {}
        for tp in self._consumer.assignment():
            position = await self._consumer.position(tp)
            offsets[f"{tp.topic}:{tp.partition}"] = position

        return offsets
