from types import SimpleNamespace

from app.services.endurance import CAP_HOURS, estimate_endurance, format_duration
from app.services.scoring import calculate_category_score

HOUSE = SimpleNamespace(adults=2, children=0, pets=0)


def factor(e, key):
    return next(f for f in e.factors if f.key == key)


def test_water_hours_from_litres_per_person():
    e = estimate_endurance(
        {"water_litres_stored": "16", "food_days_stored": "14", "heat_grid_independent": True, "heat_independent_type": "natural_gas"},
        HOUSE,
    )
    assert factor(e, "water").hours == 48  # 16 L / (4 L x 2 people) = 2 days
    assert e.bottleneck.key == "water"
    assert e.hours == 48
    assert not e.meets_goal


def test_well_with_backup_means_water_is_not_the_limit():
    e = estimate_endurance({"water_well": True, "water_well_backup": True}, HOUSE)
    assert factor(e, "water").hours == CAP_HOURS


def test_unheated_house_depends_on_blankets_and_clothing():
    bare = factor(estimate_endurance({}, HOUSE), "heat").hours
    layered = factor(
        estimate_endurance(
            {"heat_spare_blankets": True, "heat_cold_weather_clothing": True}, HOUSE
        ),
        "heat",
    ).hours
    assert bare == 12 and layered == 36


def test_natural_gas_generator_runs_powered_heat_indefinitely():
    e = estimate_endurance(
        {"heat_powered_source": True, "power_generator_watts": "3000",
         "power_generator_fuel": "natural_gas"},
        HOUSE,
    )
    assert factor(e, "heat").unlimited
    assert "natural-gas generator" in factor(e, "heat").note


def test_gasoline_generator_heat_limited_by_fuel():
    # 2 kW x 0.5 L/h = 1 L/h, 20 L = 20 h of heat, then 12 h unheated (no blankets)
    e = estimate_endurance(
        {"heat_powered_source": True, "power_generator_watts": "2000",
         "power_generator_fuel": "gasoline", "power_fuel_litres": "20"},
        HOUSE,
    )
    assert factor(e, "heat").hours == 32
    assert "about 20 hours" in factor(e, "heat").note


def test_generator_with_no_fuel_does_not_run_well_pump():
    e = estimate_endurance(
        {"water_well": True, "water_well_backup": True, "water_litres_stored": "8",
         "power_generator_watts": "3000"},
        HOUSE,
    )
    assert factor(e, "water").hours == 24  # only the 8 L stored
    assert "has no fuel" in factor(e, "water").note


def test_unfuelled_generator_does_not_power_heat_or_medical():
    e = estimate_endurance(
        {"heat_powered_source": True, "medications_power_device": True,
         "power_generator_watts": "5000"},
        HOUSE,
    )
    assert factor(e, "heat").hours == 12  # unheated house, no blankets
    assert factor(e, "medications").hours == 0


def test_dual_fuel_adds_gasoline_and_propane():
    from app.services.scoring import generator_runtime_hours

    hours = generator_runtime_hours({"power_generator_watts": "2000", "power_generator_fuel": "dual_fuel",
                                     "power_fuel_litres": "10", "power_propane_tanks": "1"})
    assert round(hours, 1) == round(10 / 1.0 + 20 / 1.1, 1)


def test_medical_device_limited_by_battery():
    e = estimate_endurance({"medications_power_device": True, "power_battery_wh": "600"}, HOUSE)
    assert round(factor(e, "medications").hours) == 8  # 600 Wh x 0.85 / 60 W


def test_no_medical_factor_when_not_needed():
    assert all(f.key != "medications" for f in estimate_endurance({}, HOUSE).factors)


def test_next_limit_says_what_runs_out_after_the_bottleneck():
    e = estimate_endurance(
        {"water_litres_stored": "8", "food_days_stored": "4", "heat_grid_independent": True, "heat_independent_type": "natural_gas"}, HOUSE
    )
    assert e.bottleneck.key == "water" and e.next_limit.key == "food"


def test_well_prepared_household_meets_goal():
    e = estimate_endurance(
        {
            "water_well": True,
            "water_well_backup": True,
            "food_days_stored": "10",
            "heat_grid_independent": True,
            "heat_independent_type": "natural_gas",
        },
        HOUSE,
    )
    assert e.meets_goal and e.hours == 240 and e.bottleneck.key == "food"


def test_format_duration():
    assert format_duration(0) == "0 hours"
    assert format_duration(0.5) == "under an hour"
    assert format_duration(1) == "1 hour"
    assert format_duration(30) == "30 hours"
    assert format_duration(84) == "3.5 days"
    assert format_duration(CAP_HOURS) == "2+ weeks"


def test_medical_device_without_backup_is_critical():
    hh = SimpleNamespace(adults=1, children=0, pets=0)
    r = calculate_category_score("medications", {"medications_power_device": True}, hh)
    assert r.severity == "critical"
    assert "backup power for the medical device" in r.gap_summary
    ok = calculate_category_score(
        "medications", {"medications_power_device": True, "power_battery_wh": "600"}, hh
    )
    assert ok.score == 100.0 and ok.gap_summary is None


def test_food_note_mentions_stove_without_fuel():
    e = estimate_endurance({"food_days_stored": "5", "food_manual_cooking": True,
                            "food_cooking_type": "camp_stove"}, HOUSE)
    assert "camp stove has no fuel" in factor(e, "food").note


def test_wood_stove_burns_its_firewood_then_house_cools():
    e = estimate_endurance({"heat_grid_independent": True, "heat_independent_type": "wood_stove",
                            "heat_fuel_days": "3"}, HOUSE)
    assert factor(e, "heat").hours == 72 + 12
    assert "fuel for about 3 days" in factor(e, "heat").note


def test_wood_stove_without_firewood_is_no_heat():
    e = estimate_endurance({"heat_grid_independent": True, "heat_independent_type": "wood_stove"}, HOUSE)
    assert factor(e, "heat").hours == 12
    assert "has no firewood" in factor(e, "heat").note
