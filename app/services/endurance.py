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
from app.services.scoring import _parse_bool, _parse_float, can_power_heat

# Public Safety Canada: be ready to take care of yourself for at least 72 hours.
TARGET_HOURS = 72
# Anything beyond two weeks is shown as "2+ weeks" — far past a typical outage.
CAP_HOURS = 14 * 24

USABLE_BATTERY = 0.85
POWERED_HEAT_WATTS = 300  # pellet stove / furnace blower, averaged over its cycle
MEDICAL_DEVICE_WATTS = 60  # CPAP or similar, averaged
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


def _water(answers: dict[str, Any], household: Any) -> Factor:
    per_day = SCORING_THRESHOLDS["water"]["litres_per_person_per_day"] * _people(household)
    if _parse_bool(answers.get("water_well")) and _parse_bool(answers.get("water_well_backup")):
        return Factor("water", "Water", CAP_HOURS, "Your well pump runs on backup power.")
    litres = _parse_float(answers.get("water_litres_stored"))
    note = f"{litres:g} L stored, using {per_day:g} L a day."
    if _parse_bool(answers.get("water_well")):
        note += " Your well pump stops when the power does."
    return Factor("water", "Water", _cap(litres / per_day * 24), note)


def _food(answers: dict[str, Any]) -> Factor:
    days = _parse_float(answers.get("food_days_stored"))
    note = f"{days:g} days of non-perishable food."
    if not _parse_bool(answers.get("food_manual_cooking")):
        note += " No way to cook, so it has to be no-cook food."
    return Factor("food", "Food", _cap(days * 24), note)


def _heat(answers: dict[str, Any]) -> Factor:
    if _parse_bool(answers.get("heat_grid_independent")):
        return Factor("heat", "Heat", CAP_HOURS, "Your heat source works without grid power.")

    blankets = _parse_bool(answers.get("heat_spare_blankets"))
    clothing = _parse_bool(answers.get("heat_cold_weather_clothing"))
    unheated = (
        UNHEATED_BASE_HOURS
        + (UNHEATED_BLANKETS_HOURS if blankets else 0)
        + (UNHEATED_CLOTHING_HOURS if clothing else 0)
    )
    unheated_note = f"Without heat, the house gets dangerously cold in about {unheated} hours" + (
        " even with blankets and warm clothes." if blankets and clothing else "."
    )

    if _parse_bool(answers.get("heat_powered_source")) and can_power_heat(answers):
        generator_w = _parse_float(answers.get("power_generator_watts"))
        if generator_w >= SCORING_THRESHOLDS["powered_heat"]["min_w_generator"]:
            return Factor(
                "heat",
                "Heat",
                CAP_HOURS,
                "Your generator runs your heat source — as long as you have fuel.",
            )
        battery_hours = (
            _parse_float(answers.get("power_battery_wh")) * USABLE_BATTERY / POWERED_HEAT_WATTS
        )
        return Factor(
            "heat",
            "Heat",
            _cap(battery_hours + unheated),
            f"Your battery runs your heat for about {battery_hours:.0f} hours. "
            + unheated_note.replace("Without heat", "After that"),
        )
    return Factor("heat", "Heat", _cap(unheated), unheated_note)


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
        generator_w = _parse_float(answers.get("power_generator_watts"))
        battery_wh = _parse_float(answers.get("power_battery_wh"))
        if generator_w >= MEDICAL_DEVICE_GENERATOR_W:
            limits.append((CAP_HOURS, "Your generator can run the medical device."))
        else:
            hours = battery_wh * USABLE_BATTERY / MEDICAL_DEVICE_WATTS
            note = (
                f"Your battery runs the medical device for about {hours:.0f} hours."
                if hours
                else "The medical device stops when the power goes out — there's no backup."
            )
            limits.append((hours, note))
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
