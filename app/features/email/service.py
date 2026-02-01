# app/features/email/service.py
"""
Email service for sending templated emails.
"""

from datetime import datetime
from typing import Any, Dict, List, Optional

from app.core.custom_logger import get_logger
from app.core.settings_factory import get_settings
from app.features.email.model import EmailLog, EmailStatus, EmailProvider as EmailProviderEnum
from app.features.email.providers import (
    EmailMessage,
    EmailProvider,
    SMTPProvider,
    SendGridProvider,
    SESProvider,
    ConsoleProvider,
    SendResult,
)
from app.features.email.templates import get_template_engine, initialize_built_in_templates

logger = get_logger(__name__)


class EmailService:
    """
    Service for sending emails with template support.

    Features:
    - Multiple provider support (SMTP, SendGrid, SES)
    - Template rendering
    - Email logging and tracking
    - Async sending via Celery
    """

    def __init__(self, provider: Optional[EmailProvider] = None):
        self.provider = provider or self._create_default_provider()
        self.template_engine = get_template_engine()
        self.settings = get_settings()

        # Initialize built-in templates
        initialize_built_in_templates()

    def _create_default_provider(self) -> EmailProvider:
        """Create the default email provider based on settings."""
        settings = get_settings()
        provider_type = getattr(settings, "email_provider", "console")

        if provider_type == "smtp":
            return SMTPProvider(
                host=getattr(settings, "smtp_host", "localhost"),
                port=getattr(settings, "smtp_port", 587),
                username=getattr(settings, "smtp_username", ""),
                password=getattr(settings, "smtp_password", ""),
                use_tls=getattr(settings, "smtp_use_tls", True),
                default_from=getattr(settings, "email_from", "noreply@example.com"),
            )
        elif provider_type == "sendgrid":
            return SendGridProvider(
                api_key=getattr(settings, "sendgrid_api_key", ""),
                default_from=getattr(settings, "email_from", "noreply@example.com"),
            )
        elif provider_type == "ses":
            return SESProvider(
                region=getattr(settings, "aws_region", "us-east-1"),
                access_key=getattr(settings, "aws_access_key_id", None),
                secret_key=getattr(settings, "aws_secret_access_key", None),
                default_from=getattr(settings, "email_from", "noreply@example.com"),
            )
        else:
            return ConsoleProvider()

    async def send_email(
        self,
        to_email: str,
        subject: str,
        template_name: str,
        template_data: Dict[str, Any],
        to_name: Optional[str] = None,
        from_email: Optional[str] = None,
        from_name: Optional[str] = None,
        reply_to: Optional[str] = None,
        cc: Optional[List[str]] = None,
        bcc: Optional[List[str]] = None,
        tags: Optional[List[str]] = None,
        tenant_id: Optional[int] = None,
        user_id: Optional[int] = None,
        track: bool = True,
    ) -> EmailLog:
        """
        Send a templated email.

        Args:
            to_email: Recipient email address
            subject: Email subject
            template_name: Name of the template to use
            template_data: Template variables
            to_name: Recipient name
            from_email: Sender email (uses default if not provided)
            from_name: Sender name
            reply_to: Reply-to address
            cc: CC recipients
            bcc: BCC recipients
            tags: Tags for categorization
            tenant_id: Tenant context
            user_id: User context
            track: Whether to log the email

        Returns:
            EmailLog record
        """
        # Add default template context
        full_context = {
            "app_name": self.settings.app_name,
            "year": datetime.utcnow().year,
            **template_data,
        }

        # Render templates
        html_body = self.template_engine.render(template_name, full_context, html=True)
        text_body = None
        if self.template_engine.template_exists(template_name):
            try:
                text_body = self.template_engine.render(template_name, full_context, html=False)
            except Exception:
                pass

        # Create email message
        message = EmailMessage(
            to_email=to_email,
            to_name=to_name,
            subject=subject,
            html_body=html_body,
            text_body=text_body,
            from_email=from_email or getattr(self.settings, "email_from", None),
            from_name=from_name or self.settings.app_name,
            reply_to=reply_to,
            cc=cc or [],
            bcc=bcc or [],
            tags=tags or [],
        )

        # Create log entry
        email_log = await EmailLog.create(
            to_email=to_email,
            to_name=to_name,
            from_email=message.from_email,
            from_name=message.from_name,
            reply_to=reply_to,
            cc=cc or [],
            bcc=bcc or [],
            subject=subject,
            template_name=template_name,
            template_data=self._sanitize_template_data(template_data),
            provider=self._get_provider_type(),
            status=EmailStatus.PENDING,
            tenant_id=tenant_id,
            user_id=user_id,
            tags=tags or [],
        )

        # Send email
        result = await self.provider.send(message)

        # Update log
        if result.success:
            email_log.status = EmailStatus.SENT
            email_log.message_id = result.message_id
            email_log.sent_at = datetime.utcnow()
        else:
            email_log.status = EmailStatus.FAILED
            email_log.error_message = result.error

        await email_log.save()

        logger.info(
            f"Email {'sent' if result.success else 'failed'}: {to_email}",
            extra={
                "email_id": email_log.id,
                "template": template_name,
                "success": result.success,
            },
        )

        return email_log

    async def send_raw_email(
        self,
        to_email: str,
        subject: str,
        html_body: str,
        text_body: Optional[str] = None,
        **kwargs,
    ) -> EmailLog:
        """Send an email without using a template."""
        # Create a simple log entry
        email_log = await EmailLog.create(
            to_email=to_email,
            to_name=kwargs.get("to_name"),
            from_email=kwargs.get("from_email") or getattr(self.settings, "email_from", ""),
            from_name=kwargs.get("from_name") or self.settings.app_name,
            subject=subject,
            provider=self._get_provider_type(),
            status=EmailStatus.PENDING,
            tenant_id=kwargs.get("tenant_id"),
            user_id=kwargs.get("user_id"),
        )

        message = EmailMessage(
            to_email=to_email,
            subject=subject,
            html_body=html_body,
            text_body=text_body,
            **{k: v for k, v in kwargs.items() if k in EmailMessage.__dataclass_fields__},
        )

        result = await self.provider.send(message)

        if result.success:
            email_log.status = EmailStatus.SENT
            email_log.message_id = result.message_id
            email_log.sent_at = datetime.utcnow()
        else:
            email_log.status = EmailStatus.FAILED
            email_log.error_message = result.error

        await email_log.save()
        return email_log

    def _get_provider_type(self) -> EmailProviderEnum:
        """Get the provider type enum."""
        if isinstance(self.provider, SMTPProvider):
            return EmailProviderEnum.SMTP
        elif isinstance(self.provider, SendGridProvider):
            return EmailProviderEnum.SENDGRID
        elif isinstance(self.provider, SESProvider):
            return EmailProviderEnum.SES
        else:
            return EmailProviderEnum.CONSOLE

    @staticmethod
    def _sanitize_template_data(data: Dict[str, Any]) -> Dict[str, Any]:
        """Sanitize template data for storage (remove sensitive fields)."""
        sensitive_keys = {"password", "token", "secret", "api_key"}
        return {
            k: "[REDACTED]" if k.lower() in sensitive_keys else v
            for k, v in data.items()
        }

    # Convenience methods for common emails

    async def send_welcome_email(
        self,
        to_email: str,
        user_name: str,
        verification_url: Optional[str] = None,
        **kwargs,
    ) -> EmailLog:
        """Send welcome email to new user."""
        return await self.send_email(
            to_email=to_email,
            subject=f"Welcome to {self.settings.app_name}!",
            template_name="welcome",
            template_data={
                "user_name": user_name,
                "verification_url": verification_url,
            },
            tags=["welcome", "onboarding"],
            **kwargs,
        )

    async def send_password_reset_email(
        self,
        to_email: str,
        user_name: str,
        reset_url: str,
        expires_in_hours: int = 24,
        **kwargs,
    ) -> EmailLog:
        """Send password reset email."""
        return await self.send_email(
            to_email=to_email,
            subject="Password Reset Request",
            template_name="password_reset",
            template_data={
                "user_name": user_name,
                "reset_url": reset_url,
                "expires_in_hours": expires_in_hours,
            },
            tags=["password-reset", "security"],
            **kwargs,
        )

    async def send_notification_email(
        self,
        to_email: str,
        user_name: str,
        title: str,
        message: str,
        action_url: Optional[str] = None,
        action_text: Optional[str] = None,
        **kwargs,
    ) -> EmailLog:
        """Send a notification email."""
        return await self.send_email(
            to_email=to_email,
            subject=title,
            template_name="notification",
            template_data={
                "user_name": user_name,
                "title": title,
                "message": message,
                "action_url": action_url,
                "action_text": action_text,
            },
            tags=["notification"],
            **kwargs,
        )


# Global service instance
_email_service: Optional[EmailService] = None


def get_email_service() -> EmailService:
    """Get or create the email service singleton."""
    global _email_service

    if _email_service is None:
        _email_service = EmailService()

    return _email_service
