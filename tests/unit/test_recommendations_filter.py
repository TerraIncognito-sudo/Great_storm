"""Unit tests for filter_by_budget and normalize_ranks — pure functions, no I/O."""
from app.schemas.recommendations import RecommendationItem
from app.services.recommendations import filter_by_budget, normalize_ranks

CATS = ["water", "food", "power", "heat", "communication", "first_aid"]


def _make_rec(
    priority: int,
    price_low: float,
    price_high: float | None = None,
    category: str | None = None,
    rank: int = 1,
    name: str | None = None,
) -> RecommendationItem:
    return RecommendationItem(
        category=category or CATS[priority - 1],
        product_name=name or f"Item {priority}-{rank}",
        description="desc",
        estimated_price_low=price_low,
        estimated_price_high=price_high or price_low * 1.5,
        impact_score_delta=10.0,
        priority=priority,
        rank=rank,
    )


# ── one option per category: budget fills categories in urgency order ──────────

def test_budget_covers_all():
    recs = [_make_rec(1, 10.0), _make_rec(2, 20.0), _make_rec(3, 30.0)]
    result = filter_by_budget(recs, budget=1000.0)
    assert all(r.affordable and r.in_plan for r in result)


def test_budget_zero_all_unaffordable():
    recs = [_make_rec(1, 10.0), _make_rec(2, 20.0)]
    result = filter_by_budget(recs, budget=0.0)
    assert all(not r.affordable and not r.in_plan for r in result)


def test_budget_cuts_mid_list():
    recs = [_make_rec(1, 10.0), _make_rec(2, 20.0), _make_rec(3, 30.0), _make_rec(4, 40.0)]
    result = filter_by_budget(recs, budget=35.0)  # 10 + 20 = 30, only 5 left
    assert [r.affordable for r in result] == [True, True, False, False]


def test_sorted_by_category_urgency():
    recs = [_make_rec(3, 5.0), _make_rec(1, 5.0), _make_rec(2, 5.0)]
    result = filter_by_budget(recs, budget=12.0)
    assert [r.category for r in result] == ["water", "food", "power"]
    assert [r.in_plan for r in result] == [True, True, False]


def test_returns_full_list():
    recs = [_make_rec(i, 100.0) for i in range(1, 6)]
    result = filter_by_budget(recs, budget=50.0)
    assert len(result) == 5


def test_empty_list():
    assert filter_by_budget([], budget=100.0) == []


def test_exact_budget():
    recs = [_make_rec(1, 10.0), _make_rec(2, 20.0), _make_rec(3, 30.0)]
    result = filter_by_budget(recs, budget=30.0)
    assert [r.affordable for r in result] == [True, True, False]


# ── alternatives within a category ───────────────────────────────────────────

def test_only_one_option_per_category_goes_in_plan():
    recs = [
        _make_rec(1, 60.0, category="water", rank=1),
        _make_rec(1, 20.0, category="water", rank=2),
        _make_rec(1, 25.0, category="water", rank=3),
    ]
    result = filter_by_budget(recs, budget=1000.0)
    assert [r.in_plan for r in result] == [True, False, False]


def test_falls_back_to_cheaper_option_when_top_pick_too_expensive():
    recs = [
        _make_rec(1, 400.0, category="power", rank=1, name="Power station"),
        _make_rec(1, 60.0, category="power", rank=2, name="Power banks"),
    ]
    result = filter_by_budget(recs, budget=100.0)
    assert result[0].product_name == "Power station"
    assert result[0].affordable is False and result[0].in_plan is False
    assert result[1].in_plan is True


def test_alternatives_do_not_consume_budget():
    recs = [
        _make_rec(1, 50.0, category="water", rank=1),
        _make_rec(1, 40.0, category="water", rank=2),
        _make_rec(2, 50.0, category="food", rank=1),
    ]
    result = filter_by_budget(recs, budget=100.0)
    food = [r for r in result if r.category == "food"][0]
    assert food.in_plan is True  # 50 + 50, the water alternative wasn't "bought"


# ── normalize_ranks ──────────────────────────────────────────────────────────

def test_normalize_ranks_breaks_ties():
    recs = [
        _make_rec(1, 30.0, category="water", rank=1, name="A"),
        _make_rec(1, 10.0, category="water", rank=1, name="B"),
        _make_rec(1, 20.0, category="water", rank=1, name="C"),
    ]
    result = normalize_ranks(recs)
    assert [r.rank for r in result] == [1, 2, 3]
    assert [r.product_name for r in result] == ["B", "C", "A"]  # equal impact → cheaper first


def test_normalize_ranks_groups_by_category_and_renumbers_priority():
    recs = [
        _make_rec(5, 10.0, category="food", rank=2, name="F2"),
        _make_rec(2, 10.0, category="water", rank=1, name="W1"),
        _make_rec(5, 10.0, category="food", rank=1, name="F1"),
    ]
    result = normalize_ranks(recs)
    assert [(r.category, r.rank, r.priority) for r in result] == [
        ("water", 1, 1),
        ("food", 1, 2),
        ("food", 2, 2),
    ]
    assert result[1].product_name == "F1"


import pytest  # noqa: E402


@pytest.mark.anyio
async def test_generated_items_get_store_links_and_hours(db_session):
    from unittest.mock import AsyncMock, patch

    from app.schemas.assessment import CategoryScoreResult
    from app.schemas.recommendations import LLMRecommendationResponse, RecommendationItem
    from app.services.recommendations import generate_recommendations
    from types import SimpleNamespace

    llm = LLMRecommendationResponse(recommendations=[
        RecommendationItem(category="water", product_name="3 × Reliance Aqua-Tainer 26 L", description="d",
                           estimated_price_low=75, estimated_price_high=95, impact_score_delta=60,
                           hours_added=60, priority=1, rank=1, search_query="Aqua-Tainer 26 L",
                           stores=["canadian_tire", "walmart"]),
    ])
    hh = SimpleNamespace(display_name="X", city_region="Ottawa, ON", adults=2, children=0, pets=0)
    gaps = [CategoryScoreResult(category="water", score=10, severity="critical", gap_summary="g")]
    with patch("app.services.recommendations.get_openrouter_client"), \
         patch("app.services.recommendations.chat_completion", new=AsyncMock(return_value=llm)):
        items = await generate_recommendations(1, hh, gaps, db_session, answers={})
    assert [link.title for link in items[0].retailer_links] == ["Canadian Tire", "Walmart"]
    assert items[0].hours_added == 60


def _cs(category, score):
    from app.schemas.assessment import CategoryScoreResult

    sev = "critical" if score < 40 else "warning" if score < 70 else "good"
    return CategoryScoreResult(category=category, score=score, severity=sev, gap_summary=None)


def _rec(category, delta):
    return RecommendationItem(category=category, product_name="x", description="d",
                              estimated_price_low=10, estimated_price_high=20,
                              impact_score_delta=delta, priority=1)


def test_score_impact_shows_category_and_overall_before_after():
    from app.services.recommendations import add_score_impact

    # water counts double: overall = (20*2 + 100) / 3 = 46.7 -> 47
    scores = [_cs("water", 20), _cs("food", 100)]
    [item] = add_score_impact([_rec("water", 60)], scores)
    assert (item.score_before, item.score_after) == (20, 80)
    assert item.overall_before == 47
    assert item.overall_after == 87  # (80*2 + 100) / 3 = 86.7


def test_score_impact_caps_at_100_so_full_fixes_match():
    from app.services.recommendations import add_score_impact

    scores = [_cs("water", 20), _cs("food", 100)]
    a, b = add_score_impact([_rec("water", 80), _rec("water", 95)], scores)
    assert a.score_after == b.score_after == 100
    assert a.overall_after == b.overall_after == 100
