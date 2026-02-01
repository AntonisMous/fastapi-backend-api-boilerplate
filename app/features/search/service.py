# app/features/search/service.py
"""
Search service for indexing and searching documents.
"""

from datetime import datetime
from typing import Any, Dict, List, Optional

from app.core.custom_logger import get_logger
from app.features.search.engine import SearchEngine, SearchResponse, get_search_engine

logger = get_logger(__name__)

# Index configurations
ITEM_INDEX = "items"
USER_INDEX = "users"

ITEM_SETTINGS = {
    "searchableAttributes": ["name", "description", "tags"],
    "filterableAttributes": ["tenant_id", "status", "created_by_id"],
    "sortableAttributes": ["created_at", "updated_at", "name"],
}

USER_SETTINGS = {
    "searchableAttributes": ["email", "full_name"],
    "filterableAttributes": ["tenant_id", "is_active", "is_admin"],
    "sortableAttributes": ["created_at", "email"],
}


class SearchService:
    """
    Service for full-text search operations.

    Handles indexing and searching of application entities.
    """

    def __init__(self, engine: Optional[SearchEngine] = None):
        self.engine = engine or get_search_engine()

    async def initialize_indices(self) -> None:
        """Create all search indices with proper settings."""
        await self.engine.create_index(ITEM_INDEX, settings=ITEM_SETTINGS)
        await self.engine.create_index(USER_INDEX, settings=USER_SETTINGS)
        logger.info("Search indices initialized")

    # ========================================================================
    # Item Search
    # ========================================================================

    async def index_item(
        self,
        item_id: int,
        name: str,
        description: Optional[str],
        status: str,
        tenant_id: int,
        created_by_id: int,
        tags: Optional[List[str]] = None,
        created_at: Optional[datetime] = None,
        **kwargs,
    ) -> bool:
        """Index an item for search."""
        document = {
            "id": str(item_id),
            "name": name,
            "description": description or "",
            "status": status,
            "tenant_id": tenant_id,
            "created_by_id": created_by_id,
            "tags": tags or [],
            "created_at": created_at.isoformat() if created_at else datetime.utcnow().isoformat(),
            **kwargs,
        }

        return await self.engine.index_document(ITEM_INDEX, str(item_id), document)

    async def delete_item_from_index(self, item_id: int) -> bool:
        """Remove an item from the search index."""
        return await self.engine.delete_document(ITEM_INDEX, str(item_id))

    async def search_items(
        self,
        query: str,
        tenant_id: Optional[int] = None,
        status: Optional[str] = None,
        page: int = 1,
        page_size: int = 20,
    ) -> SearchResponse:
        """
        Search items.

        Args:
            query: Search query
            tenant_id: Filter by tenant
            status: Filter by status
            page: Page number
            page_size: Results per page

        Returns:
            SearchResponse with matching items
        """
        filters = {}
        if tenant_id is not None:
            filters["tenant_id"] = tenant_id
        if status:
            filters["status"] = status

        return await self.engine.search(
            index_name=ITEM_INDEX,
            query=query,
            filters=filters,
            page=page,
            page_size=page_size,
            sort=[{"field": "_score", "order": "desc"}],
        )

    async def reindex_all_items(self, tenant_id: Optional[int] = None) -> int:
        """
        Reindex all items from the database.

        Args:
            tenant_id: Optional tenant filter

        Returns:
            Number of items indexed
        """
        from app.features.items.model import Item

        query = Item.all()
        if tenant_id:
            query = query.filter(tenant_id=tenant_id)

        items = await query.prefetch_related("tenant")

        documents = [
            {
                "id": str(item.id),
                "name": item.name,
                "description": item.description or "",
                "status": item.status,
                "tenant_id": item.tenant_id,
                "created_by_id": item.created_by_id,
                "created_at": item.created_at.isoformat(),
                "updated_at": item.updated_at.isoformat() if item.updated_at else None,
            }
            for item in items
        ]

        if documents:
            return await self.engine.bulk_index(ITEM_INDEX, documents)
        return 0

    # ========================================================================
    # User Search
    # ========================================================================

    async def index_user(
        self,
        user_id: int,
        email: str,
        full_name: Optional[str],
        tenant_id: Optional[int],
        is_active: bool,
        is_admin: bool,
        created_at: Optional[datetime] = None,
        **kwargs,
    ) -> bool:
        """Index a user for search."""
        document = {
            "id": str(user_id),
            "email": email,
            "full_name": full_name or "",
            "tenant_id": tenant_id,
            "is_active": is_active,
            "is_admin": is_admin,
            "created_at": created_at.isoformat() if created_at else datetime.utcnow().isoformat(),
            **kwargs,
        }

        return await self.engine.index_document(USER_INDEX, str(user_id), document)

    async def delete_user_from_index(self, user_id: int) -> bool:
        """Remove a user from the search index."""
        return await self.engine.delete_document(USER_INDEX, str(user_id))

    async def search_users(
        self,
        query: str,
        tenant_id: Optional[int] = None,
        is_active: Optional[bool] = None,
        page: int = 1,
        page_size: int = 20,
    ) -> SearchResponse:
        """Search users."""
        filters = {}
        if tenant_id is not None:
            filters["tenant_id"] = tenant_id
        if is_active is not None:
            filters["is_active"] = is_active

        return await self.engine.search(
            index_name=USER_INDEX,
            query=query,
            filters=filters,
            page=page,
            page_size=page_size,
        )

    # ========================================================================
    # Generic Search
    # ========================================================================

    async def search(
        self,
        index_name: str,
        query: str,
        filters: Optional[Dict[str, Any]] = None,
        page: int = 1,
        page_size: int = 20,
    ) -> SearchResponse:
        """Generic search across any index."""
        return await self.engine.search(
            index_name=index_name,
            query=query,
            filters=filters,
            page=page,
            page_size=page_size,
        )

    async def health_check(self) -> bool:
        """Check search engine health."""
        return await self.engine.health_check()


# Global service instance
_search_service: Optional[SearchService] = None


def get_search_service() -> SearchService:
    """Get or create the search service singleton."""
    global _search_service

    if _search_service is None:
        _search_service = SearchService()

    return _search_service
