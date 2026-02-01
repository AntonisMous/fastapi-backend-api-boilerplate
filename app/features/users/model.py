# app/features/users/model.py

from tortoise import fields
from tortoise.models import Model


class User(Model):
    id = fields.IntField(pk=True)
    email = fields.CharField(max_length=255, unique=True)
    hashed_password = fields.CharField(max_length=255)
    is_active = fields.BooleanField(default=True)
    is_superuser = fields.BooleanField(default=False)  # optional: for admin features
    tenant = fields.ForeignKeyField('models.Tenant', related_name='users', null=True)

    created_at = fields.DatetimeField(auto_now_add=True)
    updated_at = fields.DatetimeField(auto_now=True)

    class Meta:
        table = "users"

    @property
    def is_admin(self) -> bool:
        """Alias for is_superuser for admin checks."""
        return self.is_superuser

    def __str__(self):
        return self.email
