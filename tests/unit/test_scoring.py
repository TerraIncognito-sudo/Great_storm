"""Unit tests for the scoring service — all pure functions, no I/O."""
from datetime import date, timedelta

import pytest

from app.schemas.assessment import CategoryScoreResult
from app.schemas.households import HouseholdSchema
from app.services.scoring import calculate_category_score, calculate_overall_score
from datetime import datetime


def _household(adults=2, children=0, pets=0) -> HouseholdSchema:
    return HouseholdSchema(
        id=1,
        display_name="Test",
        city_region="Ottawa",
        adults=adults,
        children=children,
        pets=pets,
        created_at=datetime(2024, 1, 1),
        updated_at=datetime(2024, 1, 1),
    )


def _score(category: str, answers: dict, hh=None) -> CategoryScoreResult:
    if hh is None:
        hh = _household()
    return calculate_category_score(category, answers, hh)


# ── Water ──────────────────────────────────────────────────────────────────

class TestWaterScoring:
    def test_full_score_exactly_at_threshold(self):
        # 4 L/day × 18 days × 2 adults = 144 L
        result = _score("water", {"water_litres_stored": 144}, _household(adults=2))
        assert result.score == 100.0
        assert result.severity == "good"

    def test_zero_litres_is_critical(self):
        result = _score("water", {"water_litres_stored": 0})
        assert result.score == 0.0
        assert result.severity == "critical"

    def test_half_threshold_is_50(self):
        # 72 L for 2 adults (half of 144)
        result = _score("water", {"water_litres_stored": 72}, _household(adults=2))
        assert abs(result.score - 50.0) < 1.0
        assert result.severity == "warning"

    def test_exceeds_threshold_capped_at_100(self):
        result = _score("water", {"water_litres_stored": 999999})
        assert result.score == 100.0

    def test_includes_children_in_total(self):
        # 2 adults + 2 children = 4 people, need 4×18×4 = 288 L for 100%
        result_no_children = _score("water", {"water_litres_stored": 100}, _household(adults=2))
        result_with_children = _score("water", {"water_litres_stored": 100}, _household(adults=2, children=2))
        assert result_with_children.score < result_no_children.score

    def test_pets_count_half(self):
        # Pets count as 0.5 — having 2 pets should require more water than 0 pets
        result_no_pets = _score("water", {"water_litres_stored": 100}, _household(adults=2))
        result_with_pets = _score("water", {"water_litres_stored": 100}, _household(adults=2, pets=2))
        assert result_with_pets.score < result_no_pets.score

    def test_gap_summary_present_when_not_full(self):
        result = _score("water", {"water_litres_stored": 10})
        assert result.gap_summary is not None
        assert "litre" in result.gap_summary.lower()

    def test_no_gap_summary_when_full(self):
        result = _score("water", {"water_litres_stored": 999999})
        assert result.gap_summary is None


# ── Food ───────────────────────────────────────────────────────────────────

class TestFoodScoring:
    def test_14_days_with_cooking_is_100(self):
        result = _score("food", {"food_days_stored": 14, "food_manual_cooking": True,
                                 "food_cooking_fuel_days": 7})
        assert result.score == 100.0
        assert result.severity == "good"

    def test_14_days_no_cooking_is_50(self):
        result = _score("food", {"food_days_stored": 14, "food_manual_cooking": False})
        assert result.score == 50.0
        assert result.severity == "warning"

    def test_7_days_with_cooking_is_75(self):
        result = _score("food", {"food_days_stored": 7, "food_manual_cooking": True,
                                 "food_cooking_fuel_days": 10})
        assert abs(result.score - 75.0) < 1.0

    def test_zero_days_is_critical(self):
        result = _score("food", {"food_days_stored": 0, "food_manual_cooking": False})
        assert result.score == 0.0
        assert result.severity == "critical"

    def test_string_true_for_checkbox(self):
        result = _score("food", {"food_days_stored": 14, "food_manual_cooking": "true",
                                 "food_cooking_fuel_days": "7"})
        assert result.score == 100.0

    def test_stove_without_fuel_counts_as_no_cooking(self):
        result = _score("food", {"food_days_stored": 14, "food_manual_cooking": True,
                                 "food_cooking_type": "camp_stove"})
        assert result.score == 50.0
        assert "get fuel canisters for your camp stove" in result.gap_summary

    def test_partial_cooking_fuel_scales(self):
        result = _score("food", {"food_days_stored": 14, "food_manual_cooking": True,
                                 "food_cooking_type": "bbq_propane", "food_cooking_fuel_days": 3.5})
        assert result.score == 75.0
        assert "get more propane" in result.gap_summary

    def test_gas_stove_top_needs_no_stored_fuel(self):
        result = _score("food", {"food_days_stored": 14, "food_manual_cooking": True,
                                 "food_cooking_type": "gas_range"})
        assert result.score == 100.0

    def test_cooking_type_ignored_without_cooking_tick(self):
        result = _score("food", {"food_days_stored": 14, "food_cooking_type": "gas_range"})
        assert result.score == 50.0
        assert "add a way to cook" in result.gap_summary


# ── Power ──────────────────────────────────────────────────────────────────

class TestPowerScoring:
    def test_sufficient_battery_is_100(self):
        result = _score("power", {"power_battery_wh": 1000, "power_generator_watts": 0})
        assert result.score == 100.0

    def test_sufficient_generator_with_a_days_fuel_is_100(self):
        # 1.5 kW x 0.5 L/kWh x 24 h = 18 L of gasoline
        result = _score("power", {"power_battery_wh": 0, "power_generator_watts": 1500,
                                  "power_generator_fuel": "gasoline", "power_fuel_litres": 18})
        assert result.score == 100.0

    def test_generator_with_no_fuel_counts_as_no_generator(self):
        result = _score("power", {"power_generator_watts": 3500, "power_generator_fuel": "gasoline"})
        assert result.score == 0.0
        assert "no fuel stored" in result.gap_summary
        assert "about 42 L of gasoline" in result.gap_summary  # 3.5 kW x 0.5 x 24
        assert "switch to propane" in result.gap_summary

    def test_unfuelled_generator_with_small_battery_scores_like_battery_alone(self):
        result = _score("power", {"power_generator_watts": 3500, "power_battery_wh": 500})
        assert result.score == 50.0
        assert "no fuel stored" in result.gap_summary

    def test_medical_device_not_backed_by_unfuelled_generator(self):
        result = _score("medications", {"medications_power_device": True,
                                        "power_generator_watts": 3500})
        assert result.severity == "critical"

    def test_partial_fuel_scales_score(self):
        result = _score("power", {"power_generator_watts": 2000, "power_generator_fuel": "gasoline",
                                  "power_fuel_litres": 12})  # 12 h of 24
        assert result.score == 75.0

    def test_natural_gas_generator_needs_no_stored_fuel(self):
        result = _score("power", {"power_generator_watts": 3500, "power_generator_fuel": "natural_gas"})
        assert result.score == 100.0 and result.gap_summary is None

    def test_gas_line_suggests_conversion(self):
        result = _score("power", {"power_generator_watts": 3500, "power_generator_fuel": "gasoline",
                                  "power_natural_gas_line": True})
        assert "natural gas line" in result.gap_summary

    def test_propane_tanks_count(self):
        # 2 kW x 0.55 lb/kWh = 1.1 lb/h; three 20 lb tanks = 54.5 h
        result = _score("power", {"power_generator_watts": 2000, "power_generator_fuel": "propane",
                                  "power_propane_tanks": 3})
        assert result.score == 100.0

    def test_solar_alone_is_100(self):
        result = _score("power", {"power_battery_wh": 0, "power_generator_watts": 0, "power_solar_panels": True})
        assert result.score == 100.0

    def test_below_threshold_battery_is_50(self):
        result = _score("power", {"power_battery_wh": 500, "power_generator_watts": 0})
        assert result.score == 50.0
        assert result.severity == "warning"

    def test_no_backup_is_critical(self):
        result = _score("power", {"power_battery_wh": 0, "power_generator_watts": 0})
        assert result.score == 0.0
        assert result.severity == "critical"


# ── Heat ───────────────────────────────────────────────────────────────────

class TestHeatScoring:
    def test_independent_with_bedding_is_100(self):
        result = _score("heat", {"heat_grid_independent": True, "heat_independent_type": "natural_gas",
                                 "heat_spare_blankets": True})
        assert result.score == 100.0

    def test_grid_dependent_no_bedding_is_critical(self):
        result = _score("heat", {"heat_grid_independent": False, "heat_spare_blankets": False})
        assert result.score == 0.0
        assert result.severity == "critical"

    def test_independent_no_bedding_is_60(self):
        result = _score("heat", {"heat_grid_independent": True, "heat_independent_type": "wood_stove",
                                 "heat_fuel_days": 7, "heat_spare_blankets": False})
        assert result.score == 60.0
        assert result.severity == "warning"

    def test_grid_dependent_with_bedding_is_40(self):
        result = _score("heat", {"heat_grid_independent": False, "heat_spare_blankets": True})
        assert result.score == 40.0


# ── Communication ──────────────────────────────────────────────────────────

class TestCommunicationScoring:
    def test_both_is_100(self):
        result = _score("communication", {"comm_battery_radio": True, "comm_phone_power_bank": True})
        assert result.score == 100.0

    def test_radio_only_is_50(self):
        result = _score("communication", {"comm_battery_radio": True, "comm_phone_power_bank": False})
        assert result.score == 50.0

    def test_nothing_is_critical(self):
        result = _score("communication", {"comm_battery_radio": False, "comm_phone_power_bank": False})
        assert result.score == 0.0
        assert result.severity == "critical"


# ── First Aid ──────────────────────────────────────────────────────────────

class TestFirstAidScoring:
    def test_all_present_is_100(self):
        recent = (date.today() - timedelta(days=100)).isoformat()
        result = _score("first_aid", {
            "first_aid_kit_present": True,
            "first_aid_cpr_trained": True,
            "first_aid_restock_date": recent,
        })
        assert result.score == 100.0

    def test_kit_only_is_40(self):
        result = _score("first_aid", {
            "first_aid_kit_present": True,
            "first_aid_cpr_trained": False,
            "first_aid_restock_date": "",
        })
        assert result.score == 40.0

    def test_old_kit_no_restock_points(self):
        old_date = (date.today() - timedelta(days=800)).isoformat()
        result = _score("first_aid", {
            "first_aid_kit_present": True,
            "first_aid_cpr_trained": False,
            "first_aid_restock_date": old_date,
        })
        assert result.score == 40.0  # kit only, restock too old

    def test_nothing_is_critical(self):
        result = _score("first_aid", {
            "first_aid_kit_present": False,
            "first_aid_cpr_trained": False,
        })
        assert result.score == 0.0
        assert result.severity == "critical"


# ── Medications ────────────────────────────────────────────────────────────

class TestMedicationScoring:
    def test_none_required_is_100(self):
        result = _score("medications", {"medications_required": False})
        assert result.score == 100.0
        assert result.severity == "good"

    def test_30_days_supply_is_100(self):
        result = _score("medications", {
            "medications_required": True,
            "medications_days_supply": 30,
        })
        assert result.score == 100.0

    def test_15_days_supply_is_50(self):
        result = _score("medications", {
            "medications_required": True,
            "medications_days_supply": 15,
        })
        assert result.score == 50.0

    def test_zero_supply_is_critical(self):
        result = _score("medications", {
            "medications_required": True,
            "medications_days_supply": 0,
        })
        assert result.score == 0.0
        assert result.severity == "critical"


# ── Misc ───────────────────────────────────────────────────────────────────

class TestMiscScoring:
    def test_all_good_is_100(self):
        result = _score("misc", {
            "misc_pet_food_days": 7,
            "misc_vehicle_fuel_pct": 50,
            "misc_cash_on_hand": 100,
        }, _household(pets=1))
        assert result.score == 100.0

    def test_no_pets_pet_food_points_awarded(self):
        # Household has 0 pets — pet food sub-score should be full regardless
        result = _score("misc", {
            "misc_pet_food_days": 0,
            "misc_vehicle_fuel_pct": 50,
            "misc_cash_on_hand": 100,
        }, _household(pets=0))
        assert result.score == 100.0

    def test_low_fuel_loses_points(self):
        result = _score("misc", {
            "misc_vehicle_fuel_pct": 10,
            "misc_cash_on_hand": 100,
        }, _household(pets=0))
        assert result.score == 67.0

    def test_nothing_is_critical(self):
        result = _score("misc", {
            "misc_pet_food_days": 0,
            "misc_vehicle_fuel_pct": 0,
            "misc_cash_on_hand": 0,
        }, _household(pets=1))
        assert result.score == 0.0
        assert result.severity == "critical"


# ── Overall Score ──────────────────────────────────────────────────────────

class TestOverallScore:
    def _make_scores(self, overrides: dict) -> list[CategoryScoreResult]:
        categories = ["water", "food", "power", "heat", "communication", "first_aid", "medications", "misc"]
        scores = []
        for cat in categories:
            val = overrides.get(cat, 100.0)
            sev = "critical" if val < 40 else "warning" if val < 70 else "good"
            scores.append(CategoryScoreResult(category=cat, score=val, severity=sev))
        return scores

    def test_all_100_returns_100(self):
        scores = self._make_scores({})
        assert calculate_overall_score(scores) == 100

    def test_all_0_returns_0(self):
        scores = self._make_scores({cat: 0.0 for cat in ["water", "food", "power", "heat", "communication", "first_aid", "medications", "misc"]})
        assert calculate_overall_score(scores) == 0

    def test_life_safety_double_weighted(self):
        # Life-safety at 0, others at 100
        scores = self._make_scores({"water": 0, "heat": 0, "medications": 0})
        result = calculate_overall_score(scores)
        # 5 non-life-safety at 100 (weight 1 each = 500), 3 life-safety at 0 (weight 2 each = 0)
        # total_weight = 5 + 6 = 11, weighted = 500/11 ≈ 45
        assert result < 50

    def test_result_is_integer(self):
        scores = self._make_scores({"water": 33, "food": 67})
        result = calculate_overall_score(scores)
        assert isinstance(result, (int, float))
        assert result == round(result)

    def test_empty_list_returns_0(self):
        assert calculate_overall_score([]) == 0.0


# ── Unknown category ───────────────────────────────────────────────────────

def test_unknown_category_raises_value_error():
    with pytest.raises(ValueError, match="Unknown category"):
        calculate_category_score("unknown_cat", {}, _household())


# ── Power-dependent water and heat ─────────────────────────────────────────

class TestWellWater:
    def test_runnable_well_is_full_score_without_stored_water(self):
        result = _score("water", {"water_well": True, "water_well_backup": True, "water_litres_stored": 0})
        assert result.score == 100.0
        assert result.gap_summary is None

    def test_well_pump_on_unfuelled_generator_is_not_backup(self):
        result = _score("water", {"water_well": True, "water_well_backup": True,
                                  "water_litres_stored": 0, "power_generator_watts": 3500})
        assert result.score == 0.0
        assert "store fuel for the generator that runs your well pump" in result.gap_summary

    def test_well_pump_on_fuelled_generator_is_full_score(self):
        result = _score("water", {"water_well": True, "water_well_backup": True,
                                  "power_generator_watts": 3500, "power_fuel_litres": 10})
        assert result.score == 100.0

    def test_well_without_backup_scores_on_stored_water(self):
        result = _score("water", {"water_well": True, "water_litres_stored": 72}, _household(adults=2))
        assert result.score == 50.0
        assert "well pump" in result.gap_summary

    def test_backup_tick_ignored_when_not_on_well(self):
        # A leftover tick on the hidden follow-up question must not count.
        result = _score("water", {"water_well": False, "water_well_backup": True, "water_litres_stored": 0})
        assert result.score == 0.0


class TestFuelledHeat:
    def test_wood_stove_without_firewood_counts_as_no_heat(self):
        result = _score("heat", {"heat_grid_independent": True, "heat_independent_type": "wood_stove",
                                 "heat_spare_blankets": True})
        assert result.score == 40.0
        assert "get firewood for your wood stove" in result.gap_summary

    def test_propane_heater_with_part_week_scales(self):
        result = _score("heat", {"heat_grid_independent": True, "heat_independent_type": "propane",
                                 "heat_fuel_days": 3.5, "heat_spare_blankets": True})
        assert result.score == 70.0
        assert "get more propane" in result.gap_summary

    def test_gas_fireplace_needs_no_stored_fuel(self):
        result = _score("heat", {"heat_grid_independent": True, "heat_independent_type": "natural_gas",
                                 "heat_spare_blankets": True})
        assert result.score == 100.0


class TestPoweredHeat:
    def test_pellet_stove_with_fuelled_generator_counts_as_heat(self):
        result = _score("heat", {"heat_powered_source": True, "power_generator_watts": 3500,
                                 "power_generator_fuel": "gasoline", "power_fuel_litres": 20,
                                 "heat_spare_blankets": True})
        assert result.score == 100.0

    def test_pellet_stove_with_unfuelled_generator_does_not_count(self):
        result = _score("heat", {"heat_powered_source": True, "power_generator_watts": 3500,
                                 "heat_spare_blankets": True})
        assert result.score == 40.0
        assert "backup power for your heat source" in result.gap_summary

    def test_pellet_stove_with_big_battery_counts_as_heat(self):
        result = _score("heat", {"heat_powered_source": True, "power_battery_wh": 2000})
        assert result.score == 60.0

    def test_pellet_stove_without_backup_power_does_not_count(self):
        result = _score("heat", {"heat_powered_source": True, "power_battery_wh": 500,
                                 "heat_spare_blankets": True})
        assert result.score == 40.0
        assert "backup power for your heat source" in result.gap_summary

    def test_generator_alone_without_powered_heat_source_is_not_heat(self):
        result = _score("heat", {"power_generator_watts": 5000})
        assert result.score == 0.0
        assert "heat source that works without power" in result.gap_summary
