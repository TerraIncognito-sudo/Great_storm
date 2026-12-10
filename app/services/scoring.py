"""
Pure, side-effect-free scoring functions.
No database I/O, no external calls.
"""

import logging
from datetime import date, datetime
from typing import Any

from app.assessment_config.questions import LIFE_SAFETY_CATEGORIES, SCORING_THRESHOLDS
from app.schemas.assessment import CategoryScoreResult
from app.schemas.households import HouseholdSchema

logger = logging.getLogger(__name__)


def _severity(score: float) -> str:
    if score < 40:
        return "critical"
    if score < 70:
        return "warning"
    return "good"


def _parse_bool(val: Any) -> bool:
    if isinstance(val, bool):
        return val
    if isinstance(val, str):
        return val.lower() in ("true", "1", "yes", "on")
    return bool(val)


def _parse_float(val: Any, default: float = 0.0) -> float:
    try:
        return float(val)
    except (TypeError, ValueError):
        return default


def _score_water(answers: dict[str, Any], household: HouseholdSchema) -> tuple[float, str | None]:
    t = SCORING_THRESHOLDS["water"]
    total_people = household.adults + household.children + (household.pets * 0.5)
    total_people = max(total_people, 1)
    target_litres = t["litres_per_person_per_day"] * t["target_days"] * total_people
    litres = _parse_float(answers.get("water_litres_stored", 0))
    on_well = _parse_bool(answers.get("water_well", False))
    if on_well and _parse_bool(answers.get("water_well_backup", False)):
        # The household can keep its well pump running, so tap water keeps flowing.
        return 100.0, None

    score = min(100.0, (litres / target_litres) * 100.0) if target_litres > 0 else 0.0
    gap = None
    if score < 100:
        needed = max(0, target_litres - litres)
        gap = f"Store {needed:.0f} more litres to reach {t['target_days']}-day supply"
        if on_well:
            gap += ", or set up backup power for your well pump"
    return score, gap


def _score_food(answers: dict[str, Any]) -> tuple[float, str | None]:
    t = SCORING_THRESHOLDS["food"]
    days = _parse_float(answers.get("food_days_stored", 0))
    has_cooking = _parse_bool(answers.get("food_manual_cooking", False))
    food_score = min(50.0, (days / t["target_days"]) * 50.0) if t["target_days"] > 0 else 0.0
    cooking_score = 50.0 if has_cooking else 0.0
    score = food_score + cooking_score
    gap = None
    if score < 100:
        parts = []
        if days < t["target_days"]:
            parts.append(f"increase food stores to {t['target_days']} days")
        if not has_cooking:
            parts.append("add a manual cooking method")
        gap = "To improve: " + " and ".join(parts) if parts else None
    return score, gap


GENERATOR_FUELS = ("gasoline", "diesel", "propane", "dual_fuel", "natural_gas")


def generator_fuel(answers: dict[str, Any]) -> str:
    fuel = str(answers.get("power_generator_fuel") or "gasoline")
    return fuel if fuel in GENERATOR_FUELS else "gasoline"


def generator_runtime_hours(answers: dict[str, Any]) -> float:
    """
    Hours the generator can run steadily (about half load) on the fuel on hand.
    0 with no generator; infinity on natural gas, which keeps flowing in a power outage.
    """
    t = SCORING_THRESHOLDS["generator_fuel"]
    kw = _parse_float(answers.get("power_generator_watts", 0)) / 1000
    if kw <= 0:
        return 0.0
    fuel = generator_fuel(answers)
    if fuel == "natural_gas":
        return float("inf")
    hours = 0.0
    litres = _parse_float(answers.get("power_fuel_litres", 0))
    if fuel in ("gasoline", "dual_fuel"):
        hours += litres / (t["gasoline_l_per_kw_h"] * kw)
    elif fuel == "diesel":
        hours += litres / (t["diesel_l_per_kw_h"] * kw)
    if fuel in ("propane", "dual_fuel"):
        pounds = _parse_float(answers.get("power_propane_tanks", 0)) * t["propane_tank_lb"]
        hours += pounds / (t["propane_lb_per_kw_h"] * kw)
    return hours


def generator_fuel_needed(answers: dict[str, Any], hours: float) -> str:
    """How much of the generator's fuel it takes to run for `hours`, in words."""
    t = SCORING_THRESHOLDS["generator_fuel"]
    kw = _parse_float(answers.get("power_generator_watts", 0)) / 1000
    fuel = generator_fuel(answers)
    if fuel == "propane":
        tanks = hours * t["propane_lb_per_kw_h"] * kw / t["propane_tank_lb"]
        return f"about {max(1, round(tanks + 0.49))} full 20 lb propane tanks"
    rate = t["diesel_l_per_kw_h"] if fuel == "diesel" else t["gasoline_l_per_kw_h"]
    name = "diesel" if fuel == "diesel" else "gasoline"
    return f"about {hours * rate * kw:.0f} L of {name}"


def _score_power(answers: dict[str, Any]) -> tuple[float, str | None]:
    t = SCORING_THRESHOLDS["power"]
    ft = SCORING_THRESHOLDS["generator_fuel"]
    battery_wh = _parse_float(answers.get("power_battery_wh", 0))
    generator_w = _parse_float(answers.get("power_generator_watts", 0))
    has_solar = _parse_bool(answers.get("power_solar_panels", False))

    if battery_wh >= t["min_wh_battery"] or has_solar:
        score = 100.0
        gap = None
    elif generator_w >= t["min_w_generator"]:
        # A generator only helps for as long as its fuel lasts.
        runtime = generator_runtime_hours(answers)
        target = ft["target_hours"]
        if runtime >= target:
            score, gap = 100.0, None
        else:
            score = 50.0 + 50.0 * runtime / target
            have = "no fuel stored" if runtime == 0 else f"fuel for about {runtime:.0f} hours"
            gap = (
                f"Your generator has {have} — store {generator_fuel_needed(answers, target)} "
                f"to run it for {target} hours"
            )
            if _parse_bool(answers.get("power_natural_gas_line")):
                gap += ", or convert it to run on your natural gas line"
            elif generator_fuel(answers) != "propane":
                gap += ", or switch to propane, which stores for years"
    elif battery_wh > 0 or generator_w > 0:
        score = 50.0
        gap = (
            f"Upgrade battery to {t['min_wh_battery']} Wh or generator to {t['min_w_generator']} W"
        )
    else:
        score = 0.0
        gap = f"No power backup — add battery ({t['min_wh_battery']} Wh) or generator ({t['min_w_generator']} W)"
    return score, gap


def can_power_heat(answers: dict[str, Any]) -> bool:
    """Whether the household's backup power can run a plug-in heat source."""
    t = SCORING_THRESHOLDS["powered_heat"]
    generator_w = _parse_float(answers.get("power_generator_watts", 0))
    battery_wh = _parse_float(answers.get("power_battery_wh", 0))
    return generator_w >= t["min_w_generator"] or battery_wh >= t["min_wh_battery"]


def _score_heat(answers: dict[str, Any]) -> tuple[float, str | None]:
    t = SCORING_THRESHOLDS["heat"]
    pt = SCORING_THRESHOLDS["powered_heat"]
    grid_independent = _parse_bool(answers.get("heat_grid_independent", False))
    powered_source = _parse_bool(answers.get("heat_powered_source", False))
    spare_blankets = _parse_bool(answers.get("heat_spare_blankets", False))
    # A pellet stove or furnace counts as a working heat source when backup power can run it.
    has_heat = grid_independent or (powered_source and can_power_heat(answers))
    score = 0.0
    if has_heat:
        score += t["source_points"]
    if spare_blankets:
        score += t["bedding_points"]
    gap = None
    if score < 100:
        parts = []
        if not has_heat:
            if powered_source:
                parts.append(
                    f"get backup power for your heat source (a {pt['min_w_generator']} W+ "
                    f"generator or {pt['min_wh_battery']} Wh+ battery)"
                )
            else:
                parts.append("add a grid-independent heat source")
        if not spare_blankets:
            parts.append("stock spare blankets or sleeping bags")
        gap = "To improve: " + " and ".join(parts) if parts else None
    return score, gap


def _score_communication(answers: dict[str, Any]) -> tuple[float, str | None]:
    t = SCORING_THRESHOLDS["communication"]
    has_radio = _parse_bool(answers.get("comm_battery_radio", False))
    has_phone_bank = _parse_bool(answers.get("comm_phone_power_bank", False))
    score = 0.0
    if has_radio:
        score += t["radio_points"]
    if has_phone_bank:
        score += t["phone_bank_points"]
    gap = None
    if score < 100:
        parts = []
        if not has_radio:
            parts.append("add a battery or hand-crank radio")
        if not has_phone_bank:
            parts.append("add a phone power bank")
        gap = "To improve: " + " and ".join(parts) if parts else None
    return score, gap


def _score_first_aid(answers: dict[str, Any]) -> tuple[float, str | None]:
    t = SCORING_THRESHOLDS["first_aid"]
    kit = _parse_bool(answers.get("first_aid_kit_present", False))
    cpr = _parse_bool(answers.get("first_aid_cpr_trained", False))
    restock_raw = answers.get("first_aid_restock_date", "")
    score = 0.0
    if kit:
        score += t["kit_points"]
    if cpr:
        score += t["cpr_points"]
    if kit and restock_raw:
        try:
            restock_date: date | None = None
            if isinstance(restock_raw, str) and restock_raw:
                restock_date = datetime.fromisoformat(restock_raw).date()
            elif isinstance(restock_raw, (date, datetime)):
                restock_date = restock_raw if isinstance(restock_raw, date) else restock_raw.date()
            if restock_date:
                years_since = (date.today() - restock_date).days / 365.25
                if years_since <= t["restock_max_years"]:
                    score += t["restock_points"]
        except (ValueError, TypeError):
            pass
    gap = None
    if score < 100:
        parts = []
        if not kit:
            parts.append("get a first aid kit")
        if not cpr:
            parts.append("get CPR training")
        if kit and score < 100 and len(parts) == 0:
            parts.append(
                f"restock your kit (last done over {t['restock_max_years']} years ago or unknown)"
            )
        gap = "To improve: " + " and ".join(parts) if parts else None
    return score, gap


def has_medical_device_backup(answers: dict[str, Any]) -> bool:
    t = SCORING_THRESHOLDS["medical_device"]
    return (
        _parse_float(answers.get("power_battery_wh", 0)) >= t["min_wh_battery"]
        or _parse_float(answers.get("power_generator_watts", 0)) >= t["min_w_generator"]
    )


def _score_medications(answers: dict[str, Any]) -> tuple[float, str | None]:
    t = SCORING_THRESHOLDS["medications"]
    dt = SCORING_THRESHOLDS["medical_device"]
    required = _parse_bool(answers.get("medications_required", False))
    device = _parse_bool(answers.get("medications_power_device", False))
    score = 100.0
    parts = []
    if required:
        days = _parse_float(answers.get("medications_days_supply", 0))
        score = min(100.0, (days / t["target_days"]) * 100.0) if t["target_days"] > 0 else 0.0
        if score < 100:
            parts.append(f"Increase medication supply to {t['target_days']} days on hand")
    if device and not has_medical_device_backup(answers):
        # A powered medical device with no backup is a life-safety gap on its own.
        score = min(score, float(dt["no_backup_max_score"]))
        parts.append(
            f"get backup power for the medical device (a {dt['min_wh_battery']} Wh+ "
            f"power station or a generator)"
        )
    gap = None
    if parts:
        gap = " and ".join(parts)
        gap = gap[0].upper() + gap[1:]
    return score, gap


def _score_misc(answers: dict[str, Any], household: HouseholdSchema) -> tuple[float, str | None]:
    t = SCORING_THRESHOLDS["misc"]
    score = 0.0
    gaps = []

    # Pet food — full points if no pets
    if household.pets == 0:
        score += t["pet_food_points"]
    else:
        pet_food_days = _parse_float(answers.get("misc_pet_food_days", 0))
        if pet_food_days >= t["pet_food_target_days"]:
            score += t["pet_food_points"]
        else:
            gaps.append(f"store {t['pet_food_target_days']} days of pet food")

    fuel_pct = _parse_float(answers.get("misc_vehicle_fuel_pct", 0))
    if fuel_pct >= t["vehicle_fuel_min_pct"]:
        score += t["vehicle_fuel_points"]
    else:
        gaps.append("keep vehicle fuel above 50%")

    cash = _parse_float(answers.get("misc_cash_on_hand", 0))
    if cash > 0:
        score += t["cash_points"]
    else:
        gaps.append("keep cash on hand")

    gap = ("To improve: " + ", ".join(gaps)) if gaps else None
    return score, gap


_SCORERS = {
    "water": _score_water,
    "food": _score_food,
    "power": _score_power,
    "heat": _score_heat,
    "communication": _score_communication,
    "first_aid": _score_first_aid,
    "medications": _score_medications,
    "misc": _score_misc,
}


def calculate_category_score(
    category: str,
    answers: dict[str, Any],
    household: HouseholdSchema,
) -> CategoryScoreResult:
    """
    Pure function. Returns CategoryScoreResult.
    Raises ValueError if category is unrecognised.
    """
    if category not in _SCORERS:
        raise ValueError(f"Unknown category: {category!r}")

    scorer = _SCORERS[category]
    # water and misc scorers need household; others do not
    if category in ("water", "misc"):
        raw_score, gap = scorer(answers, household)
    else:
        raw_score, gap = scorer(answers)

    return CategoryScoreResult(
        category=category,
        score=round(raw_score, 2),
        severity=_severity(raw_score),
        gap_summary=gap,
    )


def calculate_overall_score(category_scores: list[CategoryScoreResult]) -> float:
    """
    Weighted average. Life-safety categories (water, heat, medications) have weight 2.
    Returns 0.0–100.0 rounded to nearest integer.
    """
    if not category_scores:
        return 0.0
    total_weighted = 0.0
    total_weight = 0.0
    for cs in category_scores:
        weight = 2.0 if cs.category in LIFE_SAFETY_CATEGORIES else 1.0
        total_weighted += cs.score * weight
        total_weight += weight
    if total_weight == 0:
        return 0.0
    return round(total_weighted / total_weight)
