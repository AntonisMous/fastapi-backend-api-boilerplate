# app/features/search/engine.py
"""
Search engine abstraction for full-text search.

Supports:
- Elasticsearch
- Meilisearch
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from app.core.custom_logger import get_logger

logger = get_logger(__name__)


@dataclass
class SearchResult:
    """Search result item."""
    id: str
    score: float
    source: Dict[str, Any]
    highlights: Dict[str, List[str]] = field(default_factory=dict)


@dataclass
class SearchResponse:
    """Search response with results and metadata."""
    hits: List[SearchResult]
    total: int
    took_ms: float
    page: int = 1
    page_size: int = 20


class SearchEngine(ABC):
    """Abstract base class for search engines."""

    @abstractmethod
    async def create_index(
        self,
        index_name: str,
        mappings: Optional[Dict] = None,
        settings: Optional[Dict] = None,
    ) -> bool:
        """Create a search index."""
        pass

    @abstractmethod
    async def delete_index(self, index_name: str) -> bool:
        """Delete a search index."""
        pass

    @abstractmethod
    async def index_document(
        self,
        index_name: str,
        doc_id: str,
        document: Dict[str, Any],
    ) -> bool:
        """Index a document."""
        pass

    @abstractmethod
    async def bulk_index(
        self,
        index_name: str,
        documents: List[Dict[str, Any]],
        id_field: str = "id",
    ) -> int:
        """Bulk index documents."""
        pass

    @abstractmethod
    async def delete_document(self, index_name: str, doc_id: str) -> bool:
        """Delete a document from the index."""
        pass

    @abstractmethod
    async def search(
        self,
        index_name: str,
        query: str,
        filters: Optional[Dict[str, Any]] = None,
        page: int = 1,
        page_size: int = 20,
        sort: Optional[List[Dict]] = None,
    ) -> SearchResponse:
        """Search documents."""
        pass

    @abstractmethod
    async def health_check(self) -> bool:
        """Check search engine connectivity."""
        pass


class ElasticsearchEngine(SearchEngine):
    """Elasticsearch search engine implementation."""

    def __init__(
        self,
        hosts: List[str],
        username: Optional[str] = None,
        password: Optional[str] = None,
        api_key: Optional[str] = None,
    ):
        self.hosts = hosts
        self.username = username
        self.password = password
        self.api_key = api_key
        self._client = None

    async def _get_client(self):
        """Get or create Elasticsearch client."""
        if self._client is None:
            from elasticsearch import AsyncElasticsearch

            auth = None
            if self.username and self.password:
                auth = (self.username, self.password)

            self._client = AsyncElasticsearch(
                hosts=self.hosts,
                basic_auth=auth,
                api_key=self.api_key,
            )

        return self._client

    async def create_index(
        self,
        index_name: str,
        mappings: Optional[Dict] = None,
        settings: Optional[Dict] = None,
    ) -> bool:
        """Create an Elasticsearch index."""
        client = await self._get_client()

        body = {}
        if mappings:
            body["mappings"] = mappings
        if settings:
            body["settings"] = settings

        try:
            await client.indices.create(index=index_name, body=body)
            logger.info(f"Created Elasticsearch index: {index_name}")
            return True
        except Exception as e:
            if "resource_already_exists" in str(e).lower():
                return True
            logger.error(f"Failed to create index {index_name}: {e}")
            return False

    async def delete_index(self, index_name: str) -> bool:
        """Delete an Elasticsearch index."""
        client = await self._get_client()

        try:
            await client.indices.delete(index=index_name)
            logger.info(f"Deleted Elasticsearch index: {index_name}")
            return True
        except Exception as e:
            logger.error(f"Failed to delete index {index_name}: {e}")
            return False

    async def index_document(
        self,
        index_name: str,
        doc_id: str,
        document: Dict[str, Any],
    ) -> bool:
        """Index a document in Elasticsearch."""
        client = await self._get_client()

        try:
            await client.index(index=index_name, id=doc_id, document=document)
            return True
        except Exception as e:
            logger.error(f"Failed to index document {doc_id}: {e}")
            return False

    async def bulk_index(
        self,
        index_name: str,
        documents: List[Dict[str, Any]],
        id_field: str = "id",
    ) -> int:
        """Bulk index documents."""
        client = await self._get_client()
        from elasticsearch.helpers import async_bulk

        actions = [
            {
                "_index": index_name,
                "_id": doc.get(id_field),
                "_source": doc,
            }
            for doc in documents
        ]

        try:
            success, failed = await async_bulk(client, actions)
            logger.info(f"Bulk indexed {success} documents to {index_name}")
            return success
        except Exception as e:
            logger.error(f"Bulk index failed: {e}")
            return 0

    async def delete_document(self, index_name: str, doc_id: str) -> bool:
        """Delete a document from Elasticsearch."""
        client = await self._get_client()

        try:
            await client.delete(index=index_name, id=doc_id)
            return True
        except Exception as e:
            logger.error(f"Failed to delete document {doc_id}: {e}")
            return False

    async def search(
        self,
        index_name: str,
        query: str,
        filters: Optional[Dict[str, Any]] = None,
        page: int = 1,
        page_size: int = 20,
        sort: Optional[List[Dict]] = None,
    ) -> SearchResponse:
        """Search documents in Elasticsearch."""
        client = await self._get_client()

        # Build query
        es_query = {
            "bool": {
                "must": [
                    {
                        "multi_match": {
                            "query": query,
                            "fields": ["*"],
                            "type": "best_fields",
                            "fuzziness": "AUTO",
                        }
                    }
                ]
            }
        }

        # Add filters
        if filters:
            filter_clauses = []
            for field, value in filters.items():
                if isinstance(value, list):
                    filter_clauses.append({"terms": {field: value}})
                else:
                    filter_clauses.append({"term": {field: value}})
            es_query["bool"]["filter"] = filter_clauses

        body = {
            "query": es_query,
            "from": (page - 1) * page_size,
            "size": page_size,
            "highlight": {
                "fields": {"*": {}},
            },
        }

        if sort:
            body["sort"] = sort

        try:
            response = await client.search(index=index_name, body=body)

            hits = []
            for hit in response["hits"]["hits"]:
                hits.append(SearchResult(
                    id=hit["_id"],
                    score=hit["_score"],
                    source=hit["_source"],
                    highlights=hit.get("highlight", {}),
                ))

            return SearchResponse(
                hits=hits,
                total=response["hits"]["total"]["value"],
                took_ms=response["took"],
                page=page,
                page_size=page_size,
            )

        except Exception as e:
            logger.error(f"Search failed: {e}")
            return SearchResponse(hits=[], total=0, took_ms=0, page=page, page_size=page_size)

    async def health_check(self) -> bool:
        """Check Elasticsearch connectivity."""
        client = await self._get_client()

        try:
            health = await client.cluster.health()
            return health["status"] in ("green", "yellow")
        except Exception as e:
            logger.error(f"Elasticsearch health check failed: {e}")
            return False


class MeilisearchEngine(SearchEngine):
    """Meilisearch search engine implementation."""

    def __init__(self, host: str, api_key: Optional[str] = None):
        self.host = host
        self.api_key = api_key
        self._client = None

    async def _get_client(self):
        """Get or create Meilisearch client."""
        if self._client is None:
            import meilisearch

            self._client = meilisearch.Client(self.host, self.api_key)

        return self._client

    async def create_index(
        self,
        index_name: str,
        mappings: Optional[Dict] = None,
        settings: Optional[Dict] = None,
    ) -> bool:
        """Create a Meilisearch index."""
        client = await self._get_client()

        try:
            task = client.create_index(index_name, {"primaryKey": "id"})
            client.wait_for_task(task.task_uid)

            # Apply settings if provided
            if settings:
                index = client.index(index_name)
                if "searchableAttributes" in settings:
                    index.update_searchable_attributes(settings["searchableAttributes"])
                if "filterableAttributes" in settings:
                    index.update_filterable_attributes(settings["filterableAttributes"])
                if "sortableAttributes" in settings:
                    index.update_sortable_attributes(settings["sortableAttributes"])

            logger.info(f"Created Meilisearch index: {index_name}")
            return True

        except Exception as e:
            if "already exists" in str(e).lower():
                return True
            logger.error(f"Failed to create index {index_name}: {e}")
            return False

    async def delete_index(self, index_name: str) -> bool:
        """Delete a Meilisearch index."""
        client = await self._get_client()

        try:
            task = client.delete_index(index_name)
            client.wait_for_task(task.task_uid)
            logger.info(f"Deleted Meilisearch index: {index_name}")
            return True
        except Exception as e:
            logger.error(f"Failed to delete index {index_name}: {e}")
            return False

    async def index_document(
        self,
        index_name: str,
        doc_id: str,
        document: Dict[str, Any],
    ) -> bool:
        """Index a document in Meilisearch."""
        client = await self._get_client()

        try:
            document["id"] = doc_id
            index = client.index(index_name)
            task = index.add_documents([document])
            client.wait_for_task(task.task_uid)
            return True
        except Exception as e:
            logger.error(f"Failed to index document {doc_id}: {e}")
            return False

    async def bulk_index(
        self,
        index_name: str,
        documents: List[Dict[str, Any]],
        id_field: str = "id",
    ) -> int:
        """Bulk index documents in Meilisearch."""
        client = await self._get_client()

        try:
            index = client.index(index_name)
            task = index.add_documents(documents, primary_key=id_field)
            client.wait_for_task(task.task_uid)
            logger.info(f"Bulk indexed {len(documents)} documents to {index_name}")
            return len(documents)
        except Exception as e:
            logger.error(f"Bulk index failed: {e}")
            return 0

    async def delete_document(self, index_name: str, doc_id: str) -> bool:
        """Delete a document from Meilisearch."""
        client = await self._get_client()

        try:
            index = client.index(index_name)
            task = index.delete_document(doc_id)
            client.wait_for_task(task.task_uid)
            return True
        except Exception as e:
            logger.error(f"Failed to delete document {doc_id}: {e}")
            return False

    async def search(
        self,
        index_name: str,
        query: str,
        filters: Optional[Dict[str, Any]] = None,
        page: int = 1,
        page_size: int = 20,
        sort: Optional[List[Dict]] = None,
    ) -> SearchResponse:
        """Search documents in Meilisearch."""
        client = await self._get_client()

        try:
            index = client.index(index_name)

            params = {
                "offset": (page - 1) * page_size,
                "limit": page_size,
                "attributesToHighlight": ["*"],
            }

            # Build filter string
            if filters:
                filter_parts = []
                for field, value in filters.items():
                    if isinstance(value, list):
                        filter_parts.append(f"{field} IN {value}")
                    else:
                        filter_parts.append(f"{field} = {value}")
                params["filter"] = " AND ".join(filter_parts)

            if sort:
                params["sort"] = [f"{s['field']}:{s.get('order', 'asc')}" for s in sort]

            response = index.search(query, params)

            hits = []
            for hit in response["hits"]:
                doc_id = str(hit.get("id", ""))
                highlights = hit.get("_formatted", {})
                source = {k: v for k, v in hit.items() if not k.startswith("_")}

                hits.append(SearchResult(
                    id=doc_id,
                    score=1.0,  # Meilisearch doesn't return scores by default
                    source=source,
                    highlights={k: [v] for k, v in highlights.items()},
                ))

            return SearchResponse(
                hits=hits,
                total=response.get("estimatedTotalHits", len(hits)),
                took_ms=response.get("processingTimeMs", 0),
                page=page,
                page_size=page_size,
            )

        except Exception as e:
            logger.error(f"Search failed: {e}")
            return SearchResponse(hits=[], total=0, took_ms=0, page=page, page_size=page_size)

    async def health_check(self) -> bool:
        """Check Meilisearch connectivity."""
        client = await self._get_client()

        try:
            health = client.health()
            return health.get("status") == "available"
        except Exception as e:
            logger.error(f"Meilisearch health check failed: {e}")
            return False


# Factory function
def create_search_engine(
    engine_type: str = "meilisearch",
    **kwargs,
) -> SearchEngine:
    """
    Create a search engine instance.

    Args:
        engine_type: "elasticsearch" or "meilisearch"
        **kwargs: Engine-specific configuration

    Returns:
        SearchEngine instance
    """
    from app.core.settings_factory import get_settings
    settings = get_settings()

    if engine_type == "elasticsearch":
        return ElasticsearchEngine(
            hosts=kwargs.get("hosts", getattr(settings, "elasticsearch_hosts", ["http://localhost:9200"])),
            username=kwargs.get("username", getattr(settings, "elasticsearch_username", None)),
            password=kwargs.get("password", getattr(settings, "elasticsearch_password", None)),
        )
    elif engine_type == "meilisearch":
        return MeilisearchEngine(
            host=kwargs.get("host", getattr(settings, "meilisearch_host", "http://localhost:7700")),
            api_key=kwargs.get("api_key", getattr(settings, "meilisearch_api_key", None)),
        )
    else:
        raise ValueError(f"Unknown search engine: {engine_type}")


# Global search engine instance
_search_engine: Optional[SearchEngine] = None


def get_search_engine() -> SearchEngine:
    """Get or create the default search engine."""
    global _search_engine

    if _search_engine is None:
        from app.core.settings_factory import get_settings
        settings = get_settings()
        engine_type = getattr(settings, "search_engine", "meilisearch")
        _search_engine = create_search_engine(engine_type)

    return _search_engine
