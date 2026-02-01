# app/features/tenants/model.py

from tortoise import fields
from tortoise.models import Model


class Tenant(Model):
    id = fields.IntField(pk=True)
    name = fields.CharField(max_length=100)
    slug = fields.CharField(max_length=50, unique=True)  # URL-safe identifier
    is_active = fields.BooleanField(default=True)
    created_at = fields.DatetimeField(auto_now_add=True)
    updated_at = fields.DatetimeField(auto_now=True)

    class Meta:
        table = "tenants"

    def __str__(self):
        return self.name
