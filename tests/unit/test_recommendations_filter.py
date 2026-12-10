"""Unit tests for filter_by_budget — pure function, no I/O."""
import pytest
from app.schemas.recommendations import RecommendationItem
from app.services.recommendations import filter_by_budget


def _make_rec(priority: int, price_low: float, price_high: float | None = None) -> RecommendationItem:
    return RecommendationItem(
        category="water",
        product_name=f"Item {priority}",
        description="desc",
        estimated_price_low=price_low,
        estimated_price_high=price_high or price_low * 1.5,
        impact_score_delta=10.0,
        priority=priority,
    )


def test_budget_covers_all():
    recs = [_make_rec(1, 10.0), _make_rec(2, 20.0), _make_rec(3, 30.0)]
    result = filter_by_budget(recs, budget=1000.0)
    assert all(r.affordable for r in result)


def test_budget_zero_all_unaffordable():
    recs = [_make_rec(1, 10.0), _make_rec(2, 20.0)]
    result = filter_by_budget(recs, budget=0.0)
    assert all(not r.affordable for r in result)


def test_budget_cuts_mid_list():
    recs = [_make_rec(1, 10.0), _make_rec(2, 20.0), _make_rec(3, 30.0), _make_rec(4, 40.0)]
    result = filter_by_budget(recs, budget=35.0)  # covers 10+20=30, not 30 more
    assert result[0].affordable is True   # 10
    assert result[1].affordable is True   # 10+20=30
    assert result[2].affordable is False  # 30 > 35-30=5
    assert result[3].affordable is False


def test_sorted_by_priority():
    recs = [_make_rec(3, 5.0), _make_rec(1, 5.0), _make_rec(2, 5.0)]
    result = filter_by_budget(recs, budget=12.0)  # covers priority 1 and 2 only
    priorities = [r.priority for r in result]
    assert priorities == [1, 2, 3]
    assert result[0].affordable is True
    assert result[1].affordable is True
    assert result[2].affordable is False


def test_returns_full_list():
    recs = [_make_rec(i, 100.0) for i in range(1, 6)]
    result = filter_by_budget(recs, budget=50.0)
    assert len(result) == 5


def test_empty_list():
    result = filter_by_budget([], budget=100.0)
    assert result == []


def test_exact_budget():
    recs = [_make_rec(1, 10.0), _make_rec(2, 20.0), _make_rec(3, 30.0)]
    result = filter_by_budget(recs, budget=30.0)  # 10+20=30 exactly
    assert result[0].affordable is True
    assert result[1].affordable is True
    assert result[2].affordable is False
