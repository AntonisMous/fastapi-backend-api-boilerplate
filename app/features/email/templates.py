# app/features/email/templates.py
"""
Email template management and rendering.
"""

from pathlib import Path
from typing import Any, Dict, Optional

from jinja2 import Environment, FileSystemLoader, select_autoescape

from app.core.custom_logger import get_logger

logger = get_logger(__name__)

# Default templates directory
DEFAULT_TEMPLATES_DIR = Path(__file__).parent / "templates"


class EmailTemplateEngine:
    """
    Email template engine using Jinja2.

    Supports:
    - HTML and plain text templates
    - Template inheritance
    - Custom filters and functions
    """

    def __init__(self, templates_dir: Optional[Path] = None):
        self.templates_dir = templates_dir or DEFAULT_TEMPLATES_DIR

        # Ensure templates directory exists
        self.templates_dir.mkdir(parents=True, exist_ok=True)

        self.env = Environment(
            loader=FileSystemLoader(str(self.templates_dir)),
            autoescape=select_autoescape(["html", "xml"]),
            trim_blocks=True,
            lstrip_blocks=True,
        )

        # Add custom filters
        self.env.filters["format_date"] = self._format_date
        self.env.filters["format_currency"] = self._format_currency

    def render(
        self,
        template_name: str,
        context: Dict[str, Any],
        html: bool = True,
    ) -> str:
        """
        Render a template with context.

        Args:
            template_name: Name of the template file (without extension)
            context: Template variables
            html: If True, render HTML version; if False, render text version

        Returns:
            Rendered template string
        """
        extension = ".html" if html else ".txt"
        full_name = f"{template_name}{extension}"

        try:
            template = self.env.get_template(full_name)
            return template.render(**context)
        except Exception as e:
            logger.error(f"Template rendering failed: {e}")
            raise

    def render_string(self, template_string: str, context: Dict[str, Any]) -> str:
        """Render a template from a string."""
        template = self.env.from_string(template_string)
        return template.render(**context)

    def template_exists(self, template_name: str) -> bool:
        """Check if a template exists."""
        html_exists = (self.templates_dir / f"{template_name}.html").exists()
        txt_exists = (self.templates_dir / f"{template_name}.txt").exists()
        return html_exists or txt_exists

    @staticmethod
    def _format_date(value, format_str: str = "%B %d, %Y") -> str:
        """Format a datetime value."""
        if value is None:
            return ""
        try:
            return value.strftime(format_str)
        except Exception:
            return str(value)

    @staticmethod
    def _format_currency(value, currency: str = "USD") -> str:
        """Format a currency value."""
        try:
            if currency == "USD":
                return f"${value:,.2f}"
            elif currency == "EUR":
                return f"€{value:,.2f}"
            else:
                return f"{value:,.2f} {currency}"
        except Exception:
            return str(value)


# Global template engine
_template_engine: Optional[EmailTemplateEngine] = None


def get_template_engine() -> EmailTemplateEngine:
    """Get or create the template engine singleton."""
    global _template_engine

    if _template_engine is None:
        _template_engine = EmailTemplateEngine()

    return _template_engine


# ============================================================================
# Built-in Templates (created programmatically for the boilerplate)
# ============================================================================

BUILT_IN_TEMPLATES = {
    "welcome": {
        "html": """
<!DOCTYPE html>
<html>
<head>
    <meta charset="utf-8">
    <style>
        body { font-family: Arial, sans-serif; line-height: 1.6; color: #333; }
        .container { max-width: 600px; margin: 0 auto; padding: 20px; }
        .header { background: #4CAF50; color: white; padding: 20px; text-align: center; }
        .content { padding: 20px; background: #f9f9f9; }
        .button { display: inline-block; padding: 10px 20px; background: #4CAF50; color: white; text-decoration: none; border-radius: 5px; }
        .footer { padding: 20px; text-align: center; font-size: 12px; color: #666; }
    </style>
</head>
<body>
    <div class="container">
        <div class="header">
            <h1>Welcome to {{ app_name }}!</h1>
        </div>
        <div class="content">
            <p>Hi {{ user_name }},</p>
            <p>Thank you for signing up! We're excited to have you on board.</p>
            {% if verification_url %}
            <p>Please verify your email address by clicking the button below:</p>
            <p><a href="{{ verification_url }}" class="button">Verify Email</a></p>
            {% endif %}
            <p>If you have any questions, feel free to reply to this email.</p>
            <p>Best regards,<br>The {{ app_name }} Team</p>
        </div>
        <div class="footer">
            <p>&copy; {{ year }} {{ app_name }}. All rights reserved.</p>
        </div>
    </div>
</body>
</html>
""",
        "txt": """
Welcome to {{ app_name }}!

Hi {{ user_name }},

Thank you for signing up! We're excited to have you on board.

{% if verification_url %}
Please verify your email address by visiting:
{{ verification_url }}
{% endif %}

If you have any questions, feel free to reply to this email.

Best regards,
The {{ app_name }} Team
"""
    },
    "password_reset": {
        "html": """
<!DOCTYPE html>
<html>
<head>
    <meta charset="utf-8">
    <style>
        body { font-family: Arial, sans-serif; line-height: 1.6; color: #333; }
        .container { max-width: 600px; margin: 0 auto; padding: 20px; }
        .header { background: #2196F3; color: white; padding: 20px; text-align: center; }
        .content { padding: 20px; background: #f9f9f9; }
        .button { display: inline-block; padding: 10px 20px; background: #2196F3; color: white; text-decoration: none; border-radius: 5px; }
        .footer { padding: 20px; text-align: center; font-size: 12px; color: #666; }
        .warning { color: #f44336; font-size: 12px; }
    </style>
</head>
<body>
    <div class="container">
        <div class="header">
            <h1>Password Reset Request</h1>
        </div>
        <div class="content">
            <p>Hi {{ user_name }},</p>
            <p>We received a request to reset your password. Click the button below to create a new password:</p>
            <p><a href="{{ reset_url }}" class="button">Reset Password</a></p>
            <p class="warning">This link will expire in {{ expires_in_hours }} hours.</p>
            <p>If you didn't request this, you can safely ignore this email.</p>
            <p>Best regards,<br>The {{ app_name }} Team</p>
        </div>
        <div class="footer">
            <p>&copy; {{ year }} {{ app_name }}. All rights reserved.</p>
        </div>
    </div>
</body>
</html>
""",
        "txt": """
Password Reset Request

Hi {{ user_name }},

We received a request to reset your password. Visit the link below to create a new password:

{{ reset_url }}

This link will expire in {{ expires_in_hours }} hours.

If you didn't request this, you can safely ignore this email.

Best regards,
The {{ app_name }} Team
"""
    },
    "notification": {
        "html": """
<!DOCTYPE html>
<html>
<head>
    <meta charset="utf-8">
    <style>
        body { font-family: Arial, sans-serif; line-height: 1.6; color: #333; }
        .container { max-width: 600px; margin: 0 auto; padding: 20px; }
        .header { background: #9C27B0; color: white; padding: 20px; text-align: center; }
        .content { padding: 20px; background: #f9f9f9; }
        .footer { padding: 20px; text-align: center; font-size: 12px; color: #666; }
    </style>
</head>
<body>
    <div class="container">
        <div class="header">
            <h1>{{ title }}</h1>
        </div>
        <div class="content">
            <p>Hi {{ user_name }},</p>
            <p>{{ message }}</p>
            {% if action_url %}
            <p><a href="{{ action_url }}">{{ action_text | default('View Details') }}</a></p>
            {% endif %}
            <p>Best regards,<br>The {{ app_name }} Team</p>
        </div>
        <div class="footer">
            <p>&copy; {{ year }} {{ app_name }}. All rights reserved.</p>
        </div>
    </div>
</body>
</html>
""",
        "txt": """
{{ title }}

Hi {{ user_name }},

{{ message }}

{% if action_url %}
{{ action_text | default('View Details') }}: {{ action_url }}
{% endif %}

Best regards,
The {{ app_name }} Team
"""
    },
}


def initialize_built_in_templates(templates_dir: Optional[Path] = None) -> None:
    """Create built-in template files."""
    templates_dir = templates_dir or DEFAULT_TEMPLATES_DIR
    templates_dir.mkdir(parents=True, exist_ok=True)

    for template_name, content in BUILT_IN_TEMPLATES.items():
        html_path = templates_dir / f"{template_name}.html"
        txt_path = templates_dir / f"{template_name}.txt"

        if not html_path.exists():
            html_path.write_text(content["html"])
            logger.info(f"Created template: {html_path}")

        if not txt_path.exists():
            txt_path.write_text(content["txt"])
            logger.info(f"Created template: {txt_path}")
