from app.services.store_links import store_links


def test_builds_search_links_for_known_stores():
    links = store_links("Reliance Aqua-Tainer 26 L", ["canadian_tire", "amazon"])
    assert [link.title for link in links] == ["Canadian Tire", "Amazon.ca"]
    assert (
        links[0].url
        == "https://www.canadiantire.ca/en/search-results.html?q=Reliance+Aqua-Tainer+26+L"
    )
    assert links[1].url.startswith("https://www.amazon.ca/s?k=")


def test_ignores_unknown_and_duplicate_stores_and_caps_at_three():
    links = store_links(
        "radio", ["Canadian Tire", "bestbuy", "amazon", "amazon", "walmart", "costco"]
    )
    assert [link.title for link in links] == ["Canadian Tire", "Amazon.ca", "Walmart"]


def test_no_query_only_fixed_links():
    assert store_links("", ["amazon"]) == []
    assert [link.title for link in store_links("", ["red_cross"])] == ["Canadian Red Cross"]
    assert store_links("x", None) == []
