# app/utils/pagination.py
from typing import Any, Dict, Generic, List, Optional, Type, TypeVar

from fastapi import Query
from pydantic import BaseModel, ConfigDict, Field
from tortoise.models import Model
from tortoise.queryset import QuerySet

T = TypeVar("T")


class PageParams:
    """
    Query parameters for pagination.
    """

    def __init__(
        self,
        page: int = Query(1, ge=1, description="Page number"),
        page_size: int = Query(10, ge=1, le=100, description="Items per page"),
    ):
        self.page = page
        self.page_size = page_size


class PaginationMeta(BaseModel):
    """
    Metadata for pagination responses.
    """

    total: int = Field(..., description="Total number of items")
    page: int = Field(..., description="Current page number")
    page_size: int = Field(..., description="Number of items per page")
    pages: int = Field(..., description="Total number of pages")
    has_next: bool = Field(..., description="Whether there is a next page")
    has_previous: bool = Field(..., description="Whether there is a previous page")
    next_page: Optional[int] = Field(
        None, description="Number of the next page if available"
    )
    previous_page: Optional[int] = Field(
        None, description="Number of the previous page if available"
    )


class Page(BaseModel, Generic[T]):
    """
    Paginated response model.
    """

    items: List[T]
    meta: PaginationMeta

    model_config = ConfigDict(from_attributes=True, arbitrary_types_allowed=True)


async def paginate(
    queryset: QuerySet[Model],
    params: PageParams,
    schema_class: Optional[Type[BaseModel]] = None,
) -> Page:
    """
    Paginate a Tortoise ORM queryset.

    Args:
        queryset: Tortoise ORM QuerySet to paginate
        params: Pagination parameters
        schema_class: Optional Pydantic model class for items

    Returns:
        Page object with items and pagination metadata
    """
    # Get total count
    total = await queryset.count()

    # Calculate pagination values
    pages = max((total + params.page_size - 1) // params.page_size, 1)
    has_next = params.page < pages
    has_previous = params.page > 1
    next_page = params.page + 1 if has_next else None
    previous_page = params.page - 1 if has_previous else None

    # Calculate offset
    offset = (params.page - 1) * params.page_size

    # Get items for current page
    if offset >= total:
        items = []
    else:
        items_queryset = queryset.offset(offset).limit(params.page_size)
        if schema_class:
            items_dicts = await items_queryset.values()
            items = [schema_class.model_validate(item) for item in items_dicts]
        else:
            items = await items_queryset

    # Create pagination metadata
    pagination_meta = PaginationMeta(
        total=total,
        page=params.page,
        page_size=params.page_size,
        pages=pages,
        has_next=has_next,
        has_previous=has_previous,
        next_page=next_page,
        previous_page=previous_page,
    )

    # Return paginated response
    return Page(items=items, meta=pagination_meta)
