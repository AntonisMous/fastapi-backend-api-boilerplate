# app/features/items/schemas.py

from pydantic import BaseModel, Field, ConfigDict
from datetime import datetime
from typing import Optional


class ItemCreate(BaseModel):
    """Schema for creating a new item."""
    name: str = Field(..., min_length=1, max_length=200)
    description: Optional[str] = None


class ItemUpdate(BaseModel):
    """Schema for updating an item."""
    name: Optional[str] = Field(None, min_length=1, max_length=200)
    description: Optional[str] = None
    status: Optional[str] = Field(None, pattern='^(active|archived)$')


class ItemOut(BaseModel):
    """Schema for item output."""
    id: int
    name: str
    description: Optional[str]
    status: str
    created_by_id: int
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)
