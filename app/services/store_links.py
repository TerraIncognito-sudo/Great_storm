"""
Store search links for a recommended product, built locally (no search API).

The model names a short search query and which stores carry the item; we turn that into
search-results URLs on those stores' Canadian sites. Search links always resolve, unlike
product URLs a model might invent.
"""

from urllib.parse import quote_plus

from app.schemas.recommendations import RetailerLink

# key -> (display name, search URL template or a fixed URL)
STORES: dict[str, tuple[str, str]] = {
    "canadian_tire": ("Canadian Tire", "https://www.canadiantire.ca/en/search-results.html?q={q}"),
    "home_depot": ("Home Depot", "https://www.homedepot.ca/search?q={q}"),
    "costco": ("Costco", "https://www.costco.ca/CatalogSearch?keyword={q}"),
    "walmart": ("Walmart", "https://www.walmart.ca/en/search?q={q}"),
    "amazon": ("Amazon.ca", "https://www.amazon.ca/s?k={q}"),
    "red_cross": ("Canadian Red Cross", "https://www.redcross.ca/training-and-certification"),
}
DEFAULT_STORES = ["canadian_tire", "amazon"]
MAX_LINKS = 3


def store_links(search_query: str | None, stores: list[str] | None) -> list[RetailerLink]:
    query = (search_query or "").strip()
    keys = [s.strip().lower().replace(" ", "_").replace("-", "_") for s in (stores or [])]
    keys = [k for k in dict.fromkeys(keys) if k in STORES][:MAX_LINKS]
    links = []
    for key in keys:
        name, template = STORES[key]
        if "{q}" in template:
            if not query:
                continue
            links.append(RetailerLink(title=name, url=template.format(q=quote_plus(query))))
        else:
            links.append(RetailerLink(title=name, url=template))
    return links
