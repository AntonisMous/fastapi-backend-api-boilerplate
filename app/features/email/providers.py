# app/features/email/providers.py
"""
Email provider implementations.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from app.core.custom_logger import get_logger

logger = get_logger(__name__)


@dataclass
class EmailMessage:
    """Email message data structure."""
    to_email: str
    subject: str
    html_body: str
    text_body: Optional[str] = None
    to_name: Optional[str] = None
    from_email: Optional[str] = None
    from_name: Optional[str] = None
    reply_to: Optional[str] = None
    cc: List[str] = field(default_factory=list)
    bcc: List[str] = field(default_factory=list)
    headers: Dict[str, str] = field(default_factory=dict)
    attachments: List[Dict[str, Any]] = field(default_factory=list)
    tags: List[str] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class SendResult:
    """Result of sending an email."""
    success: bool
    message_id: Optional[str] = None
    error: Optional[str] = None
    provider_response: Optional[Dict] = None


class EmailProvider(ABC):
    """Abstract base class for email providers."""

    @abstractmethod
    async def send(self, message: EmailMessage) -> SendResult:
        """Send an email."""
        pass

    @abstractmethod
    async def health_check(self) -> bool:
        """Check provider connectivity."""
        pass


class SMTPProvider(EmailProvider):
    """SMTP email provider."""

    def __init__(
        self,
        host: str,
        port: int,
        username: str,
        password: str,
        use_tls: bool = True,
        default_from: Optional[str] = None,
    ):
        self.host = host
        self.port = port
        self.username = username
        self.password = password
        self.use_tls = use_tls
        self.default_from = default_from

    async def send(self, message: EmailMessage) -> SendResult:
        """Send email via SMTP."""
        import aiosmtplib
        from email.mime.multipart import MIMEMultipart
        from email.mime.text import MIMEText

        try:
            msg = MIMEMultipart("alternative")
            msg["Subject"] = message.subject
            msg["From"] = f"{message.from_name} <{message.from_email or self.default_from}>"
            msg["To"] = f"{message.to_name} <{message.to_email}>" if message.to_name else message.to_email

            if message.reply_to:
                msg["Reply-To"] = message.reply_to

            if message.cc:
                msg["Cc"] = ", ".join(message.cc)

            # Add text and HTML parts
            if message.text_body:
                msg.attach(MIMEText(message.text_body, "plain"))
            msg.attach(MIMEText(message.html_body, "html"))

            # Add custom headers
            for key, value in message.headers.items():
                msg[key] = value

            # Send
            await aiosmtplib.send(
                msg,
                hostname=self.host,
                port=self.port,
                username=self.username,
                password=self.password,
                use_tls=self.use_tls,
            )

            message_id = msg.get("Message-ID", "")
            logger.info(f"Email sent via SMTP: {message.to_email}")

            return SendResult(success=True, message_id=message_id)

        except Exception as e:
            logger.error(f"SMTP send failed: {e}")
            return SendResult(success=False, error=str(e))

    async def health_check(self) -> bool:
        """Check SMTP connectivity."""
        import aiosmtplib

        try:
            async with aiosmtplib.SMTP(
                hostname=self.host,
                port=self.port,
                use_tls=self.use_tls,
            ) as smtp:
                await smtp.login(self.username, self.password)
            return True
        except Exception as e:
            logger.error(f"SMTP health check failed: {e}")
            return False


class SendGridProvider(EmailProvider):
    """SendGrid email provider."""

    def __init__(self, api_key: str, default_from: Optional[str] = None):
        self.api_key = api_key
        self.default_from = default_from

    async def send(self, message: EmailMessage) -> SendResult:
        """Send email via SendGrid."""
        try:
            from sendgrid import SendGridAPIClient
            from sendgrid.helpers.mail import Mail, Email, To, Content

            sg = SendGridAPIClient(self.api_key)

            mail = Mail(
                from_email=Email(message.from_email or self.default_from, message.from_name),
                to_emails=To(message.to_email, message.to_name),
                subject=message.subject,
                html_content=Content("text/html", message.html_body),
            )

            if message.text_body:
                mail.add_content(Content("text/plain", message.text_body))

            if message.reply_to:
                mail.reply_to = Email(message.reply_to)

            # Add categories/tags
            for tag in message.tags:
                mail.add_category(tag)

            response = sg.send(mail)

            message_id = response.headers.get("X-Message-Id", "")
            logger.info(f"Email sent via SendGrid: {message.to_email}")

            return SendResult(
                success=response.status_code in (200, 201, 202),
                message_id=message_id,
                provider_response={"status_code": response.status_code},
            )

        except Exception as e:
            logger.error(f"SendGrid send failed: {e}")
            return SendResult(success=False, error=str(e))

    async def health_check(self) -> bool:
        """Check SendGrid API connectivity."""
        try:
            from sendgrid import SendGridAPIClient

            sg = SendGridAPIClient(self.api_key)
            # Validate API key by getting user profile
            sg.client.user.profile.get()
            return True
        except Exception as e:
            logger.error(f"SendGrid health check failed: {e}")
            return False


class SESProvider(EmailProvider):
    """AWS SES email provider."""

    def __init__(
        self,
        region: str = "us-east-1",
        access_key: Optional[str] = None,
        secret_key: Optional[str] = None,
        default_from: Optional[str] = None,
    ):
        self.region = region
        self.access_key = access_key
        self.secret_key = secret_key
        self.default_from = default_from

    async def send(self, message: EmailMessage) -> SendResult:
        """Send email via AWS SES."""
        try:
            import aioboto3

            session = aioboto3.Session()

            async with session.client(
                "ses",
                region_name=self.region,
                aws_access_key_id=self.access_key,
                aws_secret_access_key=self.secret_key,
            ) as ses:
                response = await ses.send_email(
                    Source=f"{message.from_name} <{message.from_email or self.default_from}>",
                    Destination={
                        "ToAddresses": [message.to_email],
                        "CcAddresses": message.cc,
                        "BccAddresses": message.bcc,
                    },
                    Message={
                        "Subject": {"Data": message.subject},
                        "Body": {
                            "Html": {"Data": message.html_body},
                            "Text": {"Data": message.text_body or ""},
                        },
                    },
                    ReplyToAddresses=[message.reply_to] if message.reply_to else [],
                    Tags=[{"Name": "tag", "Value": tag} for tag in message.tags[:10]],
                )

                message_id = response.get("MessageId", "")
                logger.info(f"Email sent via SES: {message.to_email}")

                return SendResult(
                    success=True,
                    message_id=message_id,
                    provider_response=response,
                )

        except Exception as e:
            logger.error(f"SES send failed: {e}")
            return SendResult(success=False, error=str(e))

    async def health_check(self) -> bool:
        """Check SES connectivity."""
        try:
            import aioboto3

            session = aioboto3.Session()

            async with session.client(
                "ses",
                region_name=self.region,
                aws_access_key_id=self.access_key,
                aws_secret_access_key=self.secret_key,
            ) as ses:
                await ses.get_send_quota()
            return True
        except Exception as e:
            logger.error(f"SES health check failed: {e}")
            return False


class ConsoleProvider(EmailProvider):
    """Console email provider for testing - logs emails instead of sending."""

    async def send(self, message: EmailMessage) -> SendResult:
        """Log email to console."""
        import uuid

        message_id = str(uuid.uuid4())

        logger.info(
            f"\n{'='*60}\n"
            f"EMAIL (Console Provider)\n"
            f"{'='*60}\n"
            f"To: {message.to_name} <{message.to_email}>\n"
            f"From: {message.from_name} <{message.from_email}>\n"
            f"Subject: {message.subject}\n"
            f"{'='*60}\n"
            f"{message.html_body[:500]}...\n"
            f"{'='*60}\n"
        )

        return SendResult(success=True, message_id=message_id)

    async def health_check(self) -> bool:
        """Console provider is always healthy."""
        return True
