# app/core/encryption.py
"""
Field-level encryption for sensitive data at rest.

Uses Fernet symmetric encryption for secure storage of PII and sensitive data.
"""

import base64
import hashlib
import logging
import os
import secrets
from typing import Any, Optional, Union

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

from app.core.config import get_settings

logger = logging.getLogger(__name__)


class EncryptionError(Exception):
    """Raised when encryption/decryption fails."""
    pass


class EncryptionService:
    """
    Service for encrypting and decrypting sensitive data.

    Uses Fernet symmetric encryption which provides:
    - AES-128-CBC encryption
    - HMAC-SHA256 authentication
    - Timestamp-based token expiration (optional)

    The encryption key is derived from the application's SECRET_KEY
    using PBKDF2 for key stretching.
    """

    _instance: Optional["EncryptionService"] = None
    _fernet: Optional[Fernet] = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __init__(self):
        if self._fernet is None:
            self._initialize()

    def _initialize(self) -> None:
        """Initialize the Fernet cipher with derived key."""
        settings = get_settings()

        # Derive a proper Fernet key from the secret key
        key = self._derive_key(settings.secret_key)
        self._fernet = Fernet(key)

        logger.info("Encryption service initialized")

    @staticmethod
    def _derive_key(secret: str, salt: Optional[bytes] = None) -> bytes:
        """
        Derive a Fernet-compatible key from a secret string.

        Uses PBKDF2 with SHA256 for key derivation.
        """
        if salt is None:
            # Use a fixed salt derived from the secret for consistency
            # In production, you might want to use a separate ENCRYPTION_SALT env var
            salt = hashlib.sha256(b"encryption-salt:" + secret.encode()).digest()[:16]

        kdf = PBKDF2HMAC(
            algorithm=hashes.SHA256(),
            length=32,
            salt=salt,
            iterations=100000,
        )

        key = base64.urlsafe_b64encode(kdf.derive(secret.encode()))
        return key

    def encrypt(self, data: Union[str, bytes]) -> str:
        """
        Encrypt data and return base64-encoded ciphertext.

        Args:
            data: String or bytes to encrypt

        Returns:
            Base64-encoded encrypted data

        Raises:
            EncryptionError: If encryption fails
        """
        if not self._fernet:
            raise EncryptionError("Encryption service not initialized")

        try:
            if isinstance(data, str):
                data = data.encode("utf-8")

            encrypted = self._fernet.encrypt(data)
            return encrypted.decode("utf-8")

        except Exception as e:
            logger.error(f"Encryption failed: {e}")
            raise EncryptionError(f"Failed to encrypt data: {e}")

    def decrypt(self, encrypted_data: str) -> str:
        """
        Decrypt base64-encoded ciphertext.

        Args:
            encrypted_data: Base64-encoded encrypted data

        Returns:
            Decrypted string

        Raises:
            EncryptionError: If decryption fails
        """
        if not self._fernet:
            raise EncryptionError("Encryption service not initialized")

        try:
            decrypted = self._fernet.decrypt(encrypted_data.encode("utf-8"))
            return decrypted.decode("utf-8")

        except InvalidToken:
            logger.error("Decryption failed: Invalid token")
            raise EncryptionError("Failed to decrypt data: Invalid or corrupted data")

        except Exception as e:
            logger.error(f"Decryption failed: {e}")
            raise EncryptionError(f"Failed to decrypt data: {e}")

    def encrypt_dict(self, data: dict, fields: list[str]) -> dict:
        """
        Encrypt specific fields in a dictionary.

        Args:
            data: Dictionary containing data
            fields: List of field names to encrypt

        Returns:
            Dictionary with specified fields encrypted
        """
        result = data.copy()

        for field in fields:
            if field in result and result[field] is not None:
                result[field] = self.encrypt(str(result[field]))

        return result

    def decrypt_dict(self, data: dict, fields: list[str]) -> dict:
        """
        Decrypt specific fields in a dictionary.

        Args:
            data: Dictionary containing encrypted data
            fields: List of field names to decrypt

        Returns:
            Dictionary with specified fields decrypted
        """
        result = data.copy()

        for field in fields:
            if field in result and result[field] is not None:
                try:
                    result[field] = self.decrypt(result[field])
                except EncryptionError:
                    # Field might not be encrypted, leave as-is
                    pass

        return result

    def is_encrypted(self, data: str) -> bool:
        """
        Check if a string appears to be Fernet-encrypted.

        This is a heuristic check based on Fernet token format.
        """
        try:
            # Fernet tokens are base64-encoded and have a specific structure
            decoded = base64.urlsafe_b64decode(data.encode())
            # Fernet tokens start with version byte (0x80) and have minimum length
            return len(decoded) >= 57 and decoded[0] == 0x80
        except Exception:
            return False

    @staticmethod
    def generate_key() -> str:
        """Generate a new Fernet-compatible encryption key."""
        return Fernet.generate_key().decode("utf-8")


# Global encryption service instance
encryption_service = EncryptionService()


def encrypt(data: Union[str, bytes]) -> str:
    """Convenience function to encrypt data."""
    return encryption_service.encrypt(data)


def decrypt(encrypted_data: str) -> str:
    """Convenience function to decrypt data."""
    return encryption_service.decrypt(encrypted_data)


class EncryptedStr:
    """
    Descriptor for encrypted string fields in models.

    Usage in a Pydantic model or dataclass:
        class User:
            ssn: EncryptedStr = EncryptedStr()

    Note: For Tortoise ORM, use the EncryptedCharField below.
    """

    def __set_name__(self, owner, name):
        self.name = name
        self.private_name = f"_encrypted_{name}"

    def __get__(self, obj, objtype=None):
        if obj is None:
            return self

        encrypted_value = getattr(obj, self.private_name, None)
        if encrypted_value is None:
            return None

        try:
            return decrypt(encrypted_value)
        except EncryptionError:
            return encrypted_value  # Return as-is if not encrypted

    def __set__(self, obj, value):
        if value is None:
            setattr(obj, self.private_name, None)
        else:
            setattr(obj, self.private_name, encrypt(str(value)))


# Tortoise ORM field for encrypted data
from tortoise import fields


class EncryptedCharField(fields.CharField):
    """
    Tortoise ORM field that automatically encrypts/decrypts string data.

    Usage:
        class User(Model):
            ssn = EncryptedCharField(max_length=500)  # Allow for encryption overhead

    Note: max_length should account for encryption overhead (~1.5x original size).
    """

    def to_db_value(self, value: Any, instance) -> Optional[str]:
        if value is None:
            return None
        return encrypt(str(value))

    def to_python_value(self, value: Any) -> Optional[str]:
        if value is None:
            return None
        try:
            return decrypt(str(value))
        except EncryptionError:
            # Return as-is if not encrypted (e.g., during migration)
            return str(value)


class EncryptedTextField(fields.TextField):
    """
    Tortoise ORM field for encrypted text data (longer content).

    Usage:
        class Document(Model):
            content = EncryptedTextField()
    """

    def to_db_value(self, value: Any, instance) -> Optional[str]:
        if value is None:
            return None
        return encrypt(str(value))

    def to_python_value(self, value: Any) -> Optional[str]:
        if value is None:
            return None
        try:
            return decrypt(str(value))
        except EncryptionError:
            return str(value)


class EncryptedJSONField(fields.JSONField):
    """
    Tortoise ORM field for encrypted JSON data.

    Encrypts the entire JSON payload.

    Usage:
        class User(Model):
            sensitive_data = EncryptedJSONField()
    """

    def to_db_value(self, value: Any, instance) -> Optional[str]:
        if value is None:
            return None
        import json
        json_str = json.dumps(value)
        return encrypt(json_str)

    def to_python_value(self, value: Any) -> Any:
        if value is None:
            return None
        try:
            import json
            decrypted = decrypt(str(value))
            return json.loads(decrypted)
        except (EncryptionError, json.JSONDecodeError):
            # Try to parse as regular JSON (migration support)
            import json
            try:
                return json.loads(str(value))
            except json.JSONDecodeError:
                return value
