import asyncio
import logging

from tavily import TavilyClient

from app.config import settings
from app.schemas.recommendations import RetailerLink

logger = logging.getLogger(__name__)


def get_tavily_client() -> TavilyClient:
    if not settings.tavily_api_key:
        raise RuntimeError("TAVILY_API_KEY is not set")
    return TavilyClient(api_key=settings.tavily_api_key)


async def search_retailer_links(
    client: TavilyClient,
    query: str,
    max_results: int = 3,
) -> list[RetailerLink]:
    """
    Performs a Tavily search and returns retailer links.
    Returns empty list on any exception.
    """
    try:
        results = await asyncio.to_thread(client.search, query, max_results=max_results)
        links = []
        for r in results.get("results", []):
            if r.get("url"):
                links.append(RetailerLink(title=r.get("title", r["url"]), url=r["url"]))
        return links[:max_results]
    except Exception as exc:
        logger.warning("Tavily search failed for %r: %s", query, exc)
        return []
