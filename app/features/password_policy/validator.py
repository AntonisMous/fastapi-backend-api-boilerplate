# app/features/password_policy/validator.py
"""
Password validation with strength checks and breach detection.
"""

import hashlib
import logging
import re
import string
from dataclasses import dataclass, field
from typing import Optional

import httpx

logger = logging.getLogger(__name__)


@dataclass
class PasswordPolicy:
    """Password policy configuration."""
    min_length: int = 8
    max_length: int = 128
    require_uppercase: bool = True
    require_lowercase: bool = True
    require_digit: bool = True
    require_special: bool = True
    check_breached: bool = True
    history_count: int = 5


@dataclass
class ValidationResult:
    """Result of password validation."""
    is_valid: bool
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    strength_score: int = 0  # 0-100
    breach_count: Optional[int] = None


class PasswordValidator:
    """
    Validates passwords against policy requirements.

    Features:
    - Length requirements
    - Character class requirements (uppercase, lowercase, digits, special)
    - Breach detection via HaveIBeenPwned API (k-anonymity)
    - Common password detection
    - Password strength scoring
    """

    # Common passwords to always reject
    COMMON_PASSWORDS = {
        "password", "123456", "12345678", "qwerty", "abc123",
        "monkey", "1234567", "letmein", "trustno1", "dragon",
        "baseball", "iloveyou", "master", "sunshine", "ashley",
        "bailey", "passw0rd", "shadow", "123123", "654321",
        "superman", "qazwsx", "michael", "football", "password1",
        "password123", "welcome", "welcome1", "admin", "admin123",
    }

    HIBP_API_URL = "https://api.pwnedpasswords.com/range/"

    def __init__(self, policy: Optional[PasswordPolicy] = None):
        self.policy = policy or PasswordPolicy()

    async def validate(
        self,
        password: str,
        check_breach: bool = True,
    ) -> ValidationResult:
        """
        Validate a password against the policy.

        Args:
            password: The password to validate
            check_breach: Whether to check HaveIBeenPwned (can be disabled for performance)

        Returns:
            ValidationResult with errors, warnings, and strength score
        """
        errors = []
        warnings = []
        strength_score = 0
        breach_count = None

        # Length checks
        if len(password) < self.policy.min_length:
            errors.append(f"Password must be at least {self.policy.min_length} characters")
        elif len(password) >= 12:
            strength_score += 20
        elif len(password) >= self.policy.min_length:
            strength_score += 10

        if len(password) > self.policy.max_length:
            errors.append(f"Password must be at most {self.policy.max_length} characters")

        # Character class checks
        has_upper = bool(re.search(r'[A-Z]', password))
        has_lower = bool(re.search(r'[a-z]', password))
        has_digit = bool(re.search(r'\d', password))
        has_special = bool(re.search(r'[!@#$%^&*(),.?":{}|<>_\-+=\[\]\\\/`~;\'']', password))

        if self.policy.require_uppercase and not has_upper:
            errors.append("Password must contain at least one uppercase letter")
        elif has_upper:
            strength_score += 15

        if self.policy.require_lowercase and not has_lower:
            errors.append("Password must contain at least one lowercase letter")
        elif has_lower:
            strength_score += 15

        if self.policy.require_digit and not has_digit:
            errors.append("Password must contain at least one digit")
        elif has_digit:
            strength_score += 15

        if self.policy.require_special and not has_special:
            errors.append("Password must contain at least one special character")
        elif has_special:
            strength_score += 20

        # Common password check
        if password.lower() in self.COMMON_PASSWORDS:
            errors.append("This password is too common")
            strength_score = min(strength_score, 10)

        # Pattern detection
        if self._has_repeated_chars(password):
            warnings.append("Password contains repeated character patterns")
            strength_score -= 10

        if self._has_sequential_chars(password):
            warnings.append("Password contains sequential characters")
            strength_score -= 10

        # Breach detection
        if check_breach and self.policy.check_breached and not errors:
            breach_count = await self._check_breach(password)
            if breach_count and breach_count > 0:
                if breach_count > 100:
                    errors.append(
                        f"This password has appeared in {breach_count:,} data breaches. "
                        "Please choose a different password."
                    )
                else:
                    warnings.append(
                        f"This password has appeared in {breach_count} data breaches. "
                        "Consider choosing a different password."
                    )
                strength_score -= 30

        # Bonus for length
        if len(password) >= 16:
            strength_score += 15

        # Ensure score is in range
        strength_score = max(0, min(100, strength_score))

        return ValidationResult(
            is_valid=len(errors) == 0,
            errors=errors,
            warnings=warnings,
            strength_score=strength_score,
            breach_count=breach_count,
        )

    def validate_sync(self, password: str) -> ValidationResult:
        """
        Synchronous validation (without breach check).

        Useful for quick validation before async operations.
        """
        import asyncio
        loop = asyncio.new_event_loop()
        try:
            return loop.run_until_complete(self.validate(password, check_breach=False))
        finally:
            loop.close()

    async def _check_breach(self, password: str) -> Optional[int]:
        """
        Check if password appears in known data breaches using HaveIBeenPwned.

        Uses k-anonymity: only sends first 5 chars of SHA1 hash.
        """
        try:
            # SHA1 hash of password
            sha1_hash = hashlib.sha1(password.encode()).hexdigest().upper()
            prefix = sha1_hash[:5]
            suffix = sha1_hash[5:]

            async with httpx.AsyncClient() as client:
                response = await client.get(
                    f"{self.HIBP_API_URL}{prefix}",
                    headers={"Add-Padding": "true"},  # Prevent timing attacks
                    timeout=5.0,
                )

                if response.status_code != 200:
                    logger.warning(f"HIBP API returned {response.status_code}")
                    return None

                # Parse response (format: HASH_SUFFIX:COUNT)
                for line in response.text.splitlines():
                    if ":" in line:
                        hash_suffix, count = line.split(":")
                        if hash_suffix == suffix:
                            return int(count)

                return 0

        except httpx.TimeoutException:
            logger.warning("HIBP API timeout")
            return None
        except Exception as e:
            logger.warning(f"HIBP check failed: {e}")
            return None

    def _has_repeated_chars(self, password: str) -> bool:
        """Check for repeated character patterns (e.g., 'aaa', '111')."""
        for i in range(len(password) - 2):
            if password[i] == password[i + 1] == password[i + 2]:
                return True
        return False

    def _has_sequential_chars(self, password: str) -> bool:
        """Check for sequential characters (e.g., 'abc', '123')."""
        sequences = [
            string.ascii_lowercase,
            string.ascii_uppercase,
            string.digits,
            "qwertyuiop",
            "asdfghjkl",
            "zxcvbnm",
        ]

        password_lower = password.lower()

        for seq in sequences:
            for i in range(len(seq) - 2):
                if seq[i:i + 3] in password_lower:
                    return True
                # Also check reverse
                if seq[i:i + 3][::-1] in password_lower:
                    return True

        return False

    def get_strength_label(self, score: int) -> str:
        """Get human-readable strength label."""
        if score >= 80:
            return "Very Strong"
        elif score >= 60:
            return "Strong"
        elif score >= 40:
            return "Moderate"
        elif score >= 20:
            return "Weak"
        else:
            return "Very Weak"
