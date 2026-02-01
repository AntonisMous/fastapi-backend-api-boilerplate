# app/messaging/kafka.py
"""
Kafka message publisher implementation.
"""

import json
import time
from typing import Optional

from aiokafka import AIOKafkaProducer

from app.core.custom_logger import get_logger
from app.core.settings_factory import get_settings
from app.core.metrics import record_message_published
from app.messaging.base import Message, MessagePublisher

logger = get_logger(__name__)
settings = get_settings()


class KafkaPublisher(MessagePublisher):
    """
    Kafka publisher using aiokafka for async Kafka communication.

    Uses tenant_id as the partition key for message ordering within a tenant.
    Topic names are converted from dot notation to underscore notation.
    """

    def __init__(
        self,
        bootstrap_servers: Optional[str] = None,
        client_id: Optional[str] = None,
    ):
        self._bootstrap_servers = bootstrap_servers or settings.kafka_bootstrap_servers
        self._client_id = client_id or settings.kafka_client_id
        self._producer: Optional[AIOKafkaProducer] = None

    def _normalize_topic_name(self, topic: str) -> str:
        """
        Convert topic name to Kafka-compatible format.

        Kafka topic names should avoid dots in some configurations,
        so we convert dots to underscores.
        """
        return topic.replace(".", "_").replace("/", "_")

    async def connect(self) -> None:
        """Establish connection to Kafka."""
        try:
            logger.info(f"Connecting to Kafka at {self._bootstrap_servers}...")

            self._producer = AIOKafkaProducer(
                bootstrap_servers=self._bootstrap_servers,
                client_id=self._client_id,
                value_serializer=lambda v: json.dumps(v).encode("utf-8"),
                key_serializer=lambda k: k.encode("utf-8") if k else None,
                acks="all",
                enable_idempotence=True,
            )

            await self._producer.start()
            logger.info("Connected to Kafka")

        except Exception as e:
            logger.error(f"Failed to connect to Kafka: {e}")
            raise

    async def disconnect(self) -> None:
        """Close connection to Kafka."""
        try:
            if self._producer:
                await self._producer.stop()
            logger.info("Disconnected from Kafka")
        except Exception as e:
            logger.error(f"Error disconnecting from Kafka: {e}")

    async def publish(self, message: Message) -> bool:
        """
        Publish a message to Kafka.

        Uses tenant_id as the partition key to ensure message ordering
        within a tenant.
        """
        if not self._producer:
            logger.error("Kafka producer not initialized")
            return False

        start_time = time.time()

        try:
            # Convert topic name
            topic = self._normalize_topic_name(message.topic)

            # Use tenant_id as partition key for ordering
            key = str(message.tenant_id) if message.tenant_id else None

            # Build message value
            value = message.to_dict()

            await self._producer.send_and_wait(
                topic=topic,
                value=value,
                key=key,
            )

            # Record metrics
            duration = time.time() - start_time
            record_message_published("kafka", message.topic, duration)

            logger.debug(f"Published message to Kafka topic: {topic}")
            return True

        except Exception as e:
            logger.error(f"Failed to publish to Kafka: {e}")
            return False

    async def health_check(self) -> bool:
        """Check Kafka connection health."""
        try:
            if self._producer:
                # Attempt to get cluster metadata as a health check
                partitions = self._producer.client.cluster.topics()
                return partitions is not None
            return False
        except Exception:
            return False
