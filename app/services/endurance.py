"""
"How long can you last?" — turns assessment answers into hours of self-sufficiency.

Pure functions, no I/O. The household can hold out until its first critical supply
runs out, so the headline number is the smallest of the life-critical factors.
These are planning estimates, not guarantees; each factor carries a note saying
what it assumed.
"""

from dataclasses import dataclass, field
from typing import Any

from app.assessment_config.questions import SCORING_THRESHOLDS
from app.services.scoring import (
    COOKING_NAMES,
    HEAT_FUEL_NAMES,
    HEAT_NAMES,
    _parse_bool,
    _parse_float,
    can_power_heat,
    cooking_fuel_days,
    cooking_type,
    generator_fuel,
    generator_runtime_hours,
    heat_fuel_days,
    heat_source_type,
    usable_generator_watts,
    well_pump_backup_works,
)

# Public Safety Canada: be ready to take care of yourself for at least 72 hours.
TARGET_HOURS = 72
# Anything beyond two weeks is shown as "2+ weeks" — far past a typical outage.
CAP_HOURS = 14 * 24

USABLE_BATTERY = 0.85
POWERED_HEAT_WATTS = 300  # pellet stove / furnace blower, averaged over its cycle
MEDICAL_DEVICE_WATTS = 60  # CPAP or similar, averaged
WELL_PUMP_AVG_WATTS = 65  # ~1 kW pump running ~1.5 h a day
MEDICAL_DEVICE_GENERATOR_W = SCORING_THRESHOLDS["medical_device"]["min_w_generator"]

# Rough time until an unheated home in freezing weather is no longer safe to stay in.
UNHEATED_BASE_HOURS = 12
UNHEATED_BLANKETS_HOURS = 12
UNHEATED_CLOTHING_HOURS = 12


@dataclass
class Factor:
    key: str
    label: str
    hours: float
    note: str

    @property
    def unlimited(self) -> bool:
        return self.hours >= CAP_HOURS


@dataclass
class Endurance:
    hours: float
    factors: list[Factor] = field(default_factory=list)
    bottleneck: Factor | None = None
    # How far the household would get if the bottleneck were fixed (next factor to run out).
    next_limit: Factor | None = None

    @property
    def meets_goal(self) -> bool:
        return self.hours >= TARGET_HOURS

    @property
    def target(self) -> int:
        return TARGET_HOURS

    @property
    def shortfall(self) -> float:
        return max(0.0, TARGET_HOURS - self.hours)


def _cap(hours: float) -> float:
    return max(0.0, min(float(CAP_HOURS), hours))


def _people(household: Any) -> float:
    return max(1.0, household.adults + household.children + household.pets * 0.5)


def _generator_hours(answers: dict[str, Any]) -> float:
    return min(float(CAP_HOURS), generator_runtime_hours(answers))


def _generator_note(answers: dict[str, Any]) -> str:
    if generator_fuel(answers) == "natural_gas":
        return "your natural-gas generator, which runs as long as the gas keeps flowing"
    hours = generator_runtime_hours(answers)
    if hours <= 0:
        return "your generator — but you have no fuel stored for it"
    return f"your generator for about {hours:.0f} hours on the fuel you have"


def _water(answers: dict[str, Any], household: Any) -> Factor:
    per_day = SCORING_THRESHOLDS["water"]["litres_per_person_per_day"] * _people(household)
    litres = _parse_float(answers.get("water_litres_stored"))
    stored_hours = litres / per_day * 24
    then_stored = f", then {litres:g} L stored." if litres else "."

    if well_pump_backup_works(answers):
        if _parse_bool(answers.get("power_solar_panels")):
            return Factor("water", "Water", CAP_HOURS, "Your well pump runs on solar backup.")
        if usable_generator_watts(answers) > 0:
            return Factor(
                "water",
                "Water",
                _cap(_generator_hours(answers) + stored_hours),
                f"Your well pump runs on {_generator_note(answers)}{then_stored}",
            )
        battery_hours = (
            _parse_float(answers.get("power_battery_wh")) * USABLE_BATTERY / WELL_PUMP_AVG_WATTS
        )
        if battery_hours <= 0:
            # They told us the pump has backup, but not on equipment we asked about.
            return Factor("water", "Water", CAP_HOURS, "Your well pump has backup power.")
        return Factor(
            "water",
            "Water",
            _cap(battery_hours + stored_hours),
            f"Your battery runs the well pump for about {battery_hours:.0f} hours{then_stored}",
        )

    note = f"{litres:g} L stored, using {per_day:g} L a day."
    if _parse_bool(answers.get("water_well_backup")) and _parse_bool(answers.get("water_well")):
        note += " The generator for your well pump has no fuel, so the pump stops too."
    elif _parse_bool(answers.get("water_well")):
        note += " Your well pump stops when the power does."
    return Factor("water", "Water", _cap(stored_hours), note)


def _food(answers: dict[str, Any]) -> Factor:
    days = _parse_float(answers.get("food_days_stored"))
    note = f"{days:g} days of non-perishable food."
    kind = cooking_type(answers)
    fuel_days = cooking_fuel_days(answers)
    if kind is None:
        note += " No way to cook, so it has to be no-cook food."
    elif fuel_days == 0:
        note += f" Your {COOKING_NAMES[kind]} has no fuel, so it has to be no-cook food."
    elif fuel_days < days:
        note += f" Cooking fuel for about {fuel_days:g} days, then no-cook food."
    return Factor("food", "Food", _cap(days * 24), note)


def _heat(answers: dict[str, Any]) -> Factor:
    kind = heat_source_type(answers)
    burner_days = heat_fuel_days(answers)
    if kind is not None and burner_days == float("inf"):
        return Factor(
            "heat",
            "Heat",
            CAP_HOURS,
            "Your gas fireplace runs on the gas line, which keeps flowing.",
        )

    blankets = _parse_bool(answers.get("heat_spare_blankets"))
    clothing = _parse_bool(answers.get("heat_cold_weather_clothing"))
    unheated = (
        UNHEATED_BASE_HOURS
        + (UNHEATED_BLANKETS_HOURS if blankets else 0)
        + (UNHEATED_CLOTHING_HOURS if clothing else 0)
    )
    cold = f"the house gets dangerously cold in about {unheated} hours" + (
        " even with blankets and warm clothes." if blankets and clothing else "."
    )

    # Burn through heat sources one after another, then the house cools.
    hours = 0.0
    notes = []
    if kind is not None:
        name = HEAT_NAMES[kind]
        if burner_days > 0:
            hours += burner_days * 24
            notes.append(f"Your {name} has fuel for about {burner_days:g} days.")
        else:
            notes.append(f"Your {name} has no {HEAT_FUEL_NAMES[kind]}, so it can't heat the house.")

    if _parse_bool(answers.get("heat_powered_source")) and can_power_heat(answers):
        if usable_generator_watts(answers) >= SCORING_THRESHOLDS["powered_heat"]["min_w_generator"]:
            gen_hours = _generator_hours(answers)
            notes.append(f"Your plug-in heat runs on {_generator_note(answers)}.")
            if gen_hours >= CAP_HOURS:
                return Factor("heat", "Heat", CAP_HOURS, " ".join(notes))
            hours += gen_hours
        else:
            battery_hours = (
                _parse_float(answers.get("power_battery_wh")) * USABLE_BATTERY / POWERED_HEAT_WATTS
            )
            hours += battery_hours
            notes.append(
                f"Your battery runs your plug-in heat for about {battery_hours:.0f} hours."
            )

    notes.append(("After that, " if hours > 0 else "Without heat, ") + cold)
    return Factor("heat", "Heat", _cap(hours + unheated), " ".join(notes))


def _medical(answers: dict[str, Any]) -> Factor | None:
    meds = _parse_bool(answers.get("medications_required"))
    device = _parse_bool(answers.get("medications_power_device"))
    if not meds and not device:
        return None
    limits: list[tuple[float, str]] = []
    if meds:
        days = _parse_float(answers.get("medications_days_supply"))
        limits.append((days * 24, f"{days:g} days of medication on hand."))
    if device:
        generator_w = usable_generator_watts(answers)
        battery_wh = _parse_float(answers.get("power_battery_wh"))
        battery_hours = battery_wh * USABLE_BATTERY / MEDICAL_DEVICE_WATTS
        if generator_w >= MEDICAL_DEVICE_GENERATOR_W:
            then = f", then about {battery_hours:.0f} hours on battery." if battery_hours else "."
            limits.append(
                (
                    _generator_hours(answers) + battery_hours,
                    f"The medical device runs on {_generator_note(answers)}{then}",
                )
            )
        elif battery_hours:
            limits.append(
                (
                    battery_hours,
                    f"Your battery runs the medical device for about {battery_hours:.0f} hours.",
                )
            )
        else:
            limits.append(
                (0, "The medical device stops when the power goes out — there's no backup.")
            )
    hours, note = min(limits, key=lambda x: x[0])
    return Factor("medications", "Medical", _cap(hours), note)


def estimate_endurance(answers: dict[str, Any], household: Any) -> Endurance:
    factors = [_water(answers, household), _food(answers), _heat(answers)]
    medical = _medical(answers)
    if medical:
        factors.append(medical)

    ordered = sorted(factors, key=lambda f: f.hours)
    bottleneck = ordered[0]
    next_limit = ordered[1] if len(ordered) > 1 else None
    return Endurance(
        hours=bottleneck.hours,
        factors=factors,
        bottleneck=bottleneck if not bottleneck.unlimited else None,
        next_limit=next_limit if next_limit and not next_limit.unlimited else None,
    )


def format_duration(hours: float | None) -> str:
    if hours is None:
        return "—"
    if hours >= CAP_HOURS:
        return "2+ weeks"
    if hours <= 0:
        return "0 hours"
    if hours < 1:
        return "under an hour"
    if hours < 48:
        h = round(hours)
        return f"{h} hour{'s' if h != 1 else ''}"
    days = hours / 24
    shown = round(days * 2) / 2  # nearest half day
    return f"{shown:g} days"
