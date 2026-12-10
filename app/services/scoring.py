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


def well_pump_backup_works(answers: dict[str, Any]) -> bool:
    """
    They said they can run the well pump in an outage. Believe it unless the only equipment
    they told us about is a generator with no fuel.
    """
    if not (
        _parse_bool(answers.get("water_well")) and _parse_bool(answers.get("water_well_backup"))
    ):
        return False
    owns_generator = _parse_float(answers.get("power_generator_watts", 0)) > 0
    other_backup = _parse_float(answers.get("power_battery_wh", 0)) > 0 or _parse_bool(
        answers.get("power_solar_panels")
    )
    return not owns_generator or usable_generator_watts(answers) > 0 or other_backup


def _score_water(answers: dict[str, Any], household: HouseholdSchema) -> tuple[float, str | None]:
    t = SCORING_THRESHOLDS["water"]
    total_people = household.adults + household.children + (household.pets * 0.5)
    total_people = max(total_people, 1)
    target_litres = t["litres_per_person_per_day"] * t["target_days"] * total_people
    litres = _parse_float(answers.get("water_litres_stored", 0))
    on_well = _parse_bool(answers.get("water_well", False))
    if well_pump_backup_works(answers):
        # The household can keep its well pump running, so tap water keeps flowing.
        return 100.0, None

    score = min(100.0, (litres / target_litres) * 100.0) if target_litres > 0 else 0.0
    gap = None
    if score < 100:
        needed = max(0, target_litres - litres)
        gap = f"Store {needed:.0f} more litres to reach {t['target_days']}-day supply"
        if on_well and _parse_bool(answers.get("water_well_backup", False)):
            gap += ", or store fuel for the generator that runs your well pump"
        elif on_well:
            gap += ", or set up backup power for your well pump"
    return score, gap


COOKING_TYPES = ("camp_stove", "bbq_propane", "charcoal", "wood_stove", "gas_range")
COOKING_FUEL_NAMES = {
    "camp_stove": "fuel canisters",
    "bbq_propane": "propane",
    "charcoal": "charcoal",
    "wood_stove": "firewood",
}
COOKING_NAMES = {
    "camp_stove": "camp stove",
    "bbq_propane": "BBQ",
    "charcoal": "charcoal grill",
    "wood_stove": "wood stove",
    "gas_range": "gas stove top",
}


def cooking_type(answers: dict[str, Any]) -> str | None:
    if not _parse_bool(answers.get("food_manual_cooking", False)):
        return None
    kind = str(answers.get("food_cooking_type") or "camp_stove")
    return kind if kind in COOKING_TYPES else "camp_stove"


def cooking_fuel_days(answers: dict[str, Any]) -> float:
    """
    Days the household can cook without power. 0 with no cooking method or no fuel for it
    (a stove without fuel is useless); infinity for a gas stove top on the gas line.
    """
    kind = cooking_type(answers)
    if kind is None:
        return 0.0
    if kind == "gas_range":
        return float("inf")
    return max(0.0, _parse_float(answers.get("food_cooking_fuel_days", 0)))


def _score_food(answers: dict[str, Any]) -> tuple[float, str | None]:
    t = SCORING_THRESHOLDS["food"]
    days = _parse_float(answers.get("food_days_stored", 0))
    kind = cooking_type(answers)
    fuel_days = cooking_fuel_days(answers)
    fuel_target = t["cooking_fuel_target_days"]
    food_score = min(50.0, (days / t["target_days"]) * 50.0) if t["target_days"] > 0 else 0.0
    cooking_score = 50.0 * min(1.0, fuel_days / fuel_target)
    score = food_score + cooking_score
    gap = None
    if score < 100:
        parts = []
        if days < t["target_days"]:
            parts.append(f"increase food stores to {t['target_days']} days")
        if kind is None:
            parts.append("add a way to cook without power")
        elif fuel_days == 0:
            parts.append(
                f"get {COOKING_FUEL_NAMES[kind]} for your {COOKING_NAMES[kind]} — "
                "it can't cook anything without fuel"
            )
        elif fuel_days < fuel_target:
            parts.append(
                f"get more {COOKING_FUEL_NAMES[kind]} (about {fuel_days:g} days now, "
                f"aim for {fuel_target})"
            )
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


def usable_generator_watts(answers: dict[str, Any]) -> float:
    """A generator with no fuel to run it counts as no generator at all."""
    if generator_runtime_hours(answers) <= 0:
        return 0.0
    return _parse_float(answers.get("power_generator_watts", 0))


def _fuel_advice(answers: dict[str, Any], target: int) -> str:
    advice = f"store {generator_fuel_needed(answers, target)} to run it for {target} hours"
    if _parse_bool(answers.get("power_natural_gas_line")):
        advice += ", or convert it to run on your natural gas line"
    elif generator_fuel(answers) != "propane":
        advice += ", or switch to propane, which stores for years"
    return advice


def _score_power(answers: dict[str, Any]) -> tuple[float, str | None]:
    t = SCORING_THRESHOLDS["power"]
    target = SCORING_THRESHOLDS["generator_fuel"]["target_hours"]
    battery_wh = _parse_float(answers.get("power_battery_wh", 0))
    owned_generator_w = _parse_float(answers.get("power_generator_watts", 0))
    generator_w = usable_generator_watts(answers)
    has_solar = _parse_bool(answers.get("power_solar_panels", False))
    unfuelled = owned_generator_w > 0 and generator_w == 0

    if battery_wh >= t["min_wh_battery"] or has_solar:
        score = 100.0
        gap = None
    elif generator_w >= t["min_w_generator"]:
        # A generator only helps for as long as its fuel lasts.
        runtime = generator_runtime_hours(answers)
        if runtime >= target:
            score, gap = 100.0, None
        else:
            score = 50.0 + 50.0 * runtime / target
            gap = f"Your generator has fuel for about {runtime:.0f} hours — " + _fuel_advice(
                answers, target
            )
    elif battery_wh > 0 or generator_w > 0:
        score = 50.0
        gap = (
            f"Upgrade battery to {t['min_wh_battery']} Wh or generator to {t['min_w_generator']} W"
        )
        if unfuelled:
            gap = (
                "Your generator has no fuel stored, so it can't help yet — "
                + _fuel_advice(answers, target)
                + f"; or upgrade your battery to {t['min_wh_battery']} Wh"
            )
    else:
        score = 0.0
        gap = f"No power backup — add battery ({t['min_wh_battery']} Wh) or generator ({t['min_w_generator']} W)"
        if unfuelled:
            gap = (
                "Your generator has no fuel stored, so you have no working backup power — "
                + _fuel_advice(answers, target)
            )
    return score, gap


def can_power_heat(answers: dict[str, Any]) -> bool:
    """Whether the household's backup power can run a plug-in heat source."""
    t = SCORING_THRESHOLDS["powered_heat"]
    generator_w = usable_generator_watts(answers)
    battery_wh = _parse_float(answers.get("power_battery_wh", 0))
    return generator_w >= t["min_w_generator"] or battery_wh >= t["min_wh_battery"]


HEAT_TYPES = ("wood_stove", "natural_gas", "propane")
HEAT_NAMES = {
    "wood_stove": "wood stove",
    "natural_gas": "gas fireplace",
    "propane": "propane heater",
}
HEAT_FUEL_NAMES = {"wood_stove": "firewood", "propane": "propane"}


def heat_source_type(answers: dict[str, Any]) -> str | None:
    """The fuel-burning heat source they have, or None."""
    if not _parse_bool(answers.get("heat_grid_independent", False)):
        return None
    kind = str(answers.get("heat_independent_type") or "wood_stove")
    return kind if kind in HEAT_TYPES else "wood_stove"


def heat_fuel_days(answers: dict[str, Any]) -> float:
    """
    Days their fuel-burning heat can run. 0 without one or without fuel for it;
    infinity for a gas fireplace on the gas line, which keeps flowing in an outage.
    """
    kind = heat_source_type(answers)
    if kind is None:
        return 0.0
    if kind == "natural_gas":
        return float("inf")
    return max(0.0, _parse_float(answers.get("heat_fuel_days", 0)))


def _score_heat(answers: dict[str, Any]) -> tuple[float, str | None]:
    t = SCORING_THRESHOLDS["heat"]
    pt = SCORING_THRESHOLDS["powered_heat"]
    kind = heat_source_type(answers)
    fuel_days = heat_fuel_days(answers)
    powered_source = _parse_bool(answers.get("heat_powered_source", False))
    spare_blankets = _parse_bool(answers.get("heat_spare_blankets", False))
    # A pellet stove or furnace counts as a working heat source when backup power can run it.
    powered_ok = powered_source and can_power_heat(answers)
    # A wood stove or propane heater counts in proportion to the fuel on hand.
    burner_share = min(1.0, fuel_days / t["fuel_target_days"])
    source_share = 1.0 if powered_ok else burner_share
    score = t["source_points"] * source_share
    if spare_blankets:
        score += t["bedding_points"]
    gap = None
    if score < 100:
        parts = []
        if source_share < 1:
            if kind is not None and fuel_days == 0:
                parts.append(
                    f"get {HEAT_FUEL_NAMES[kind]} for your {HEAT_NAMES[kind]} — "
                    "it can't heat anything without fuel"
                )
            elif kind is not None:
                parts.append(
                    f"get more {HEAT_FUEL_NAMES[kind]} (about {fuel_days:g} days now, "
                    f"aim for {t['fuel_target_days']})"
                )
            elif powered_source:
                parts.append(
                    f"get backup power for your heat source (a {pt['min_w_generator']} W+ "
                    f"generator with fuel or {pt['min_wh_battery']} Wh+ battery)"
                )
            else:
                parts.append("add a heat source that works without power")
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
        or usable_generator_watts(answers) >= t["min_w_generator"]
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
