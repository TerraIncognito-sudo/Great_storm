"""Unit tests for build_llm_prompt — pure function, no I/O."""
from datetime import datetime
import pytest
from app.schemas.assessment import CategoryScoreResult
from app.schemas.households import HouseholdSchema
from app.services.recommendations import build_llm_prompt


def _household(**kwargs) -> HouseholdSchema:
    defaults = {
        "id": 1,
        "display_name": "The Smiths",
        "city_region": "Ottawa, Ontario, Canada",
        "adults": 2,
        "children": 1,
        "pets": 1,
        "created_at": datetime(2024, 1, 1),
        "updated_at": datetime(2024, 1, 1),
    }
    defaults.update(kwargs)
    return HouseholdSchema(**defaults)


def _gap(category: str, severity: str = "critical", score: float = 20.0, summary: str | None = None):
    return CategoryScoreResult(
        category=category,
        score=score,
        severity=severity,
        gap_summary=summary or f"Gap in {category}",
    )


def test_prompt_contains_household_name():
    prompt = build_llm_prompt(_household(), [_gap("water")])
    assert "The Smiths" in prompt


def test_prompt_contains_city_region():
    prompt = build_llm_prompt(_household(), [_gap("water")])
    assert "Ottawa" in prompt


def test_prompt_contains_all_gap_categories():
    gaps = [_gap("water"), _gap("power"), _gap("heat")]
    prompt = build_llm_prompt(_household(), gaps)
    for g in gaps:
        assert g.category in prompt


def test_prompt_contains_gap_summaries():
    gaps = [_gap("water", summary="Need more water"), _gap("power", summary="Need backup power")]
    prompt = build_llm_prompt(_household(), gaps)
    assert "Need more water" in prompt
    assert "Need backup power" in prompt


def test_prompt_contains_json_instruction():
    prompt = build_llm_prompt(_household(), [_gap("water")])
    assert "JSON" in prompt
    assert "recommendations" in prompt


def test_prompt_includes_household_composition():
    hh = _household(adults=3, children=2, pets=0)
    prompt = build_llm_prompt(hh, [_gap("water")])
    assert "3" in prompt  # adults
    assert "2" in prompt  # children


def test_prompt_with_no_gaps_returns_string():
    # Edge case: should not crash with empty gaps list
    prompt = build_llm_prompt(_household(), [])
    assert isinstance(prompt, str)
    assert len(prompt) > 0


def test_prompt_describes_what_household_already_has():
    answers = {
        "water_well": True, "water_well_backup": False, "water_litres_stored": 20,
        "heat_powered_source": True, "power_generator_watts": 3500,
        "medications_power_device": True,
    }
    prompt = build_llm_prompt(_household(), [_gap("water"), _gap("heat")], answers)
    assert "NO backup power for the pump" in prompt
    assert "generator 3500 W" in prompt
    assert "NEEDS electricity" in prompt
    assert "powered medical device (CPAP, oxygen, etc.): YES" in prompt
    # survival hours are included so the model can estimate hours_added
    assert "Water: lasts" in prompt and "goal: at least 72 hours" in prompt


def test_prompt_asks_for_specific_sized_canadian_products():
    prompt = build_llm_prompt(_household(), [_gap("water")], {"water_litres_stored": 0})
    assert "CAD" in prompt and "USD" not in prompt
    assert "brand and model" in prompt
    assert "Never recommend something they already have" in prompt
    assert '"hours_added"' in prompt and '"stores"' in prompt
