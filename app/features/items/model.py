# app/features/items/model.py

from tortoise import fields
from tortoise.models import Model


class Item(Model):
    id = fields.IntField(pk=True)
    tenant = fields.ForeignKeyField('models.Tenant', related_name='items')
    name = fields.CharField(max_length=200)
    description = fields.TextField(null=True)
    status = fields.CharField(max_length=20, default='active')  # active, archived
    created_by = fields.ForeignKeyField('models.User', related_name='items')
    created_at = fields.DatetimeField(auto_now_add=True)
    updated_at = fields.DatetimeField(auto_now=True)

    class Meta:
        table = "items"

    def __str__(self):
        return self.name
