# tests/test_messaging.py
"""
Tests for messaging module: publishers, factory, and manager.
"""

import pytest
from datetime import datetime
from unittest.mock import AsyncMock, MagicMock, patch

from app.messaging.base import Message, MessagePublisher, NullPublisher
from app.messaging.factory import CompositePublisher, create_publisher
from app.messaging.manager import MessageBrokerManager


class TestMessage:
    """Tests for Message dataclass."""

    def test_message_creation_with_defaults(self):
        """Test creating a message with default values."""
        message = Message(
            topic="test.topic",
            payload={"key": "value"},
        )

        assert message.topic == "test.topic"
        assert message.payload == {"key": "value"}
        assert message.message_id is not None
        assert message.correlation_id is None
        assert message.tenant_id is None
        assert message.timestamp is not None
        assert message.headers == {}

    def test_message_creation_with_all_fields(self):
        """Test creating a message with all fields specified."""
        timestamp = datetime.utcnow()
        message = Message(
            topic="app.events.item.created",
            payload={"item_id": 1, "name": "Test"},
            message_id="custom-id",
            correlation_id="corr-123",
            tenant_id=42,
            timestamp=timestamp,
            headers={"source": "test"},
        )

        assert message.topic == "app.events.item.created"
        assert message.message_id == "custom-id"
        assert message.correlation_id == "corr-123"
        assert message.tenant_id == 42
        assert message.timestamp == timestamp
        assert message.headers == {"source": "test"}

    def test_message_to_dict(self):
        """Test converting message to dictionary."""
        message = Message(
            topic="test.topic",
            payload={"data": "test"},
            message_id="msg-123",
            correlation_id="corr-456",
            tenant_id=1,
        )

        result = message.to_dict()

        assert result["topic"] == "test.topic"
        assert result["payload"] == {"data": "test"}
        assert result["message_id"] == "msg-123"
        assert result["correlation_id"] == "corr-456"
        assert result["tenant_id"] == 1
        assert "timestamp" in result


class TestNullPublisher:
    """Tests for NullPublisher (no-op implementation)."""

    @pytest.mark.asyncio
    async def test_null_publisher_connect(self):
        """Test NullPublisher connect does nothing."""
        publisher = NullPublisher()
        await publisher.connect()  # Should not raise

    @pytest.mark.asyncio
    async def test_null_publisher_disconnect(self):
        """Test NullPublisher disconnect does nothing."""
        publisher = NullPublisher()
        await publisher.disconnect()  # Should not raise

    @pytest.mark.asyncio
    async def test_null_publisher_publish_returns_true(self):
        """Test NullPublisher publish always returns True."""
        publisher = NullPublisher()
        message = Message(topic="test", payload={})

        result = await publisher.publish(message)

        assert result is True

    @pytest.mark.asyncio
    async def test_null_publisher_health_check_returns_true(self):
        """Test NullPublisher health check always returns True."""
        publisher = NullPublisher()

        result = await publisher.health_check()

        assert result is True


class TestCompositePublisher:
    """Tests for CompositePublisher."""

    @pytest.mark.asyncio
    async def test_composite_publisher_empty(self):
        """Test CompositePublisher with no publishers."""
        composite = CompositePublisher([])

        message = Message(topic="test", payload={})
        result = await composite.publish(message)

        assert result is True

    @pytest.mark.asyncio
    async def test_composite_publisher_single(self):
        """Test CompositePublisher with single publisher."""
        mock_publisher = AsyncMock(spec=MessagePublisher)
        mock_publisher.publish.return_value = True

        composite = CompositePublisher([mock_publisher])
        message = Message(topic="test", payload={})

        result = await composite.publish(message)

        assert result is True
        mock_publisher.publish.assert_called_once_with(message)

    @pytest.mark.asyncio
    async def test_composite_publisher_multiple_all_succeed(self):
        """Test CompositePublisher with multiple publishers all succeeding."""
        mock1 = AsyncMock(spec=MessagePublisher)
        mock1.publish.return_value = True
        mock2 = AsyncMock(spec=MessagePublisher)
        mock2.publish.return_value = True

        composite = CompositePublisher([mock1, mock2])
        message = Message(topic="test", payload={})

        result = await composite.publish(message)

        assert result is True
        mock1.publish.assert_called_once()
        mock2.publish.assert_called_once()

    @pytest.mark.asyncio
    async def test_composite_publisher_one_fails(self):
        """Test CompositePublisher returns False if any publisher fails."""
        mock1 = AsyncMock(spec=MessagePublisher)
        mock1.publish.return_value = True
        mock2 = AsyncMock(spec=MessagePublisher)
        mock2.publish.return_value = False

        composite = CompositePublisher([mock1, mock2])
        message = Message(topic="test", payload={})

        result = await composite.publish(message)

        assert result is False

    @pytest.mark.asyncio
    async def test_composite_publisher_connect_all(self):
        """Test CompositePublisher connects all publishers."""
        mock1 = AsyncMock(spec=MessagePublisher)
        mock2 = AsyncMock(spec=MessagePublisher)

        composite = CompositePublisher([mock1, mock2])
        await composite.connect()

        mock1.connect.assert_called_once()
        mock2.connect.assert_called_once()

    @pytest.mark.asyncio
    async def test_composite_publisher_disconnect_all(self):
        """Test CompositePublisher disconnects all publishers."""
        mock1 = AsyncMock(spec=MessagePublisher)
        mock2 = AsyncMock(spec=MessagePublisher)

        composite = CompositePublisher([mock1, mock2])
        await composite.disconnect()

        mock1.disconnect.assert_called_once()
        mock2.disconnect.assert_called_once()

    @pytest.mark.asyncio
    async def test_composite_publisher_health_check_all_healthy(self):
        """Test CompositePublisher health check when all healthy."""
        mock1 = AsyncMock(spec=MessagePublisher)
        mock1.health_check.return_value = True
        mock2 = AsyncMock(spec=MessagePublisher)
        mock2.health_check.return_value = True

        composite = CompositePublisher([mock1, mock2])

        result = await composite.health_check()

        assert result is True

    @pytest.mark.asyncio
    async def test_composite_publisher_health_check_one_unhealthy(self):
        """Test CompositePublisher health check when one unhealthy."""
        mock1 = AsyncMock(spec=MessagePublisher)
        mock1.health_check.return_value = True
        mock2 = AsyncMock(spec=MessagePublisher)
        mock2.health_check.return_value = False

        composite = CompositePublisher([mock1, mock2])

        result = await composite.health_check()

        assert result is False

    @pytest.mark.asyncio
    async def test_add_publisher(self):
        """Test adding a publisher to composite."""
        composite = CompositePublisher()
        mock_publisher = AsyncMock(spec=MessagePublisher)
        mock_publisher.publish.return_value = True

        composite.add_publisher(mock_publisher)

        message = Message(topic="test", payload={})
        await composite.publish(message)

        mock_publisher.publish.assert_called_once()


class TestPublisherFactory:
    """Tests for create_publisher factory function."""

    @pytest.mark.asyncio
    async def test_create_publisher_no_brokers_enabled(self):
        """Test factory returns NullPublisher when no brokers enabled."""
        with patch('app.messaging.factory.settings') as mock_settings:
            mock_settings.rabbitmq_enabled = False
            mock_settings.kafka_enabled = False

            publisher = create_publisher()

            assert isinstance(publisher, NullPublisher)

    @pytest.mark.asyncio
    async def test_create_publisher_rabbitmq_only(self):
        """Test factory returns RabbitMQPublisher when only RabbitMQ enabled."""
        with patch('app.messaging.factory.settings') as mock_settings:
            mock_settings.rabbitmq_enabled = True
            mock_settings.kafka_enabled = False

            # Patch at the source module where the class is defined
            with patch('app.messaging.rabbitmq.RabbitMQPublisher') as MockRabbit:
                mock_instance = MagicMock()
                MockRabbit.return_value = mock_instance

                publisher = create_publisher()

                MockRabbit.assert_called_once()
                assert publisher == mock_instance

    @pytest.mark.asyncio
    async def test_create_publisher_kafka_only(self):
        """Test factory returns KafkaPublisher when only Kafka enabled."""
        with patch('app.messaging.factory.settings') as mock_settings:
            mock_settings.rabbitmq_enabled = False
            mock_settings.kafka_enabled = True

            # Patch at the source module where the class is defined
            with patch('app.messaging.kafka.KafkaPublisher') as MockKafka:
                mock_instance = MagicMock()
                MockKafka.return_value = mock_instance

                publisher = create_publisher()

                MockKafka.assert_called_once()
                assert publisher == mock_instance

    @pytest.mark.asyncio
    async def test_create_publisher_both_enabled(self):
        """Test factory returns CompositePublisher when both enabled."""
        with patch('app.messaging.factory.settings') as mock_settings:
            mock_settings.rabbitmq_enabled = True
            mock_settings.kafka_enabled = True

            with patch('app.messaging.rabbitmq.RabbitMQPublisher'):
                with patch('app.messaging.kafka.KafkaPublisher'):
                    publisher = create_publisher()

                    assert isinstance(publisher, CompositePublisher)


class TestMessageBrokerManager:
    """Tests for MessageBrokerManager singleton."""

    @pytest.mark.asyncio
    async def test_manager_singleton(self):
        """Test MessageBrokerManager is a singleton."""
        manager1 = MessageBrokerManager()
        manager2 = MessageBrokerManager()

        assert manager1 is manager2

    @pytest.mark.asyncio
    async def test_manager_connect(self):
        """Test manager connect creates and connects publisher."""
        # Reset singleton state
        MessageBrokerManager._instance = None
        MessageBrokerManager._publisher = None
        MessageBrokerManager._connected = False

        manager = MessageBrokerManager()

        with patch('app.messaging.manager.create_publisher') as mock_create:
            mock_publisher = AsyncMock()
            mock_create.return_value = mock_publisher

            await manager.connect()

            mock_create.assert_called_once()
            mock_publisher.connect.assert_called_once()
            assert manager.is_connected is True

    @pytest.mark.asyncio
    async def test_manager_disconnect(self):
        """Test manager disconnect."""
        # Reset singleton state
        MessageBrokerManager._instance = None
        MessageBrokerManager._publisher = None
        MessageBrokerManager._connected = False

        manager = MessageBrokerManager()

        with patch('app.messaging.manager.create_publisher') as mock_create:
            mock_publisher = AsyncMock()
            mock_create.return_value = mock_publisher

            await manager.connect()
            await manager.disconnect()

            mock_publisher.disconnect.assert_called_once()
            assert manager.is_connected is False

    @pytest.mark.asyncio
    async def test_manager_publish_without_connection(self):
        """Test publish returns False when not connected."""
        # Reset singleton state
        MessageBrokerManager._instance = None
        MessageBrokerManager._publisher = None
        MessageBrokerManager._connected = False

        manager = MessageBrokerManager()
        message = Message(topic="test", payload={})

        result = await manager.publish(message)

        assert result is False

    @pytest.mark.asyncio
    async def test_manager_health_check_no_publisher(self):
        """Test health check returns True when no publisher."""
        # Reset singleton state
        MessageBrokerManager._instance = None
        MessageBrokerManager._publisher = None
        MessageBrokerManager._connected = False

        manager = MessageBrokerManager()

        result = await manager.health_check()

        assert result is True
