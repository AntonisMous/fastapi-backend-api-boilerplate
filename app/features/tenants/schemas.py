# app/features/tenants/schemas.py

from pydantic import BaseModel, Field, ConfigDict
from datetime import datetime


class TenantOut(BaseModel):
    """Schema for tenant output."""
    id: int
    name: str
    slug: str
    is_active: bool
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class TenantCreate(BaseModel):
    """Schema for creating a new tenant."""
    name: str = Field(..., min_length=1, max_length=100)
