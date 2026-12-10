import json
import logging
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.recommendation import Recommendation
from app.schemas.assessment import CategoryScoreResult
from app.schemas.households import HouseholdSchema
from app.schemas.recommendations import LLMRecommendationResponse, RecommendationItem
from app.services.endurance import estimate_endurance, format_duration
from app.services.llm_client import LLMParseError, chat_completion, get_openrouter_client
from app.services.scoring import (
    COOKING_NAMES,
    HEAT_FUEL_NAMES,
    HEAT_NAMES,
    _parse_bool,
    _parse_float,
    calculate_overall_score,
    cooking_fuel_days,
    cooking_type,
    generator_fuel,
    generator_runtime_hours,
    heat_fuel_days,
    heat_source_type,
)
from app.services.store_links import STORES, store_links

logger = logging.getLogger(__name__)


class RecommendationGenerationError(Exception):
    """Raised when the LLM could not produce recommendations (missing key, API down, bad JSON)."""


# Baseline options shown when the LLM is unavailable (AC-06-6). Prices are rough CAD ranges.
# Each category lists alternatives for the same gap, best overall first.
def _opt(name, label, why, desc, low, high, delta):
    return {
        "product_name": name,
        "option_label": label,
        "why_choose": why,
        "description": desc,
        "estimated_price_low": low,
        "estimated_price_high": high,
        "impact_score_delta": delta,
    }


FALLBACK_CATALOG: dict[str, list[dict]] = {
    "water": [
        _opt(
            "Stackable water containers (4 × 20 L)",
            "Best overall",
            "Reusable, refillable and stores a full week for a family in a closet corner.",
            "Food-grade jugs with spigots. Fill from the tap and refresh every 6 months.",
            60,
            110,
            40,
        ),
        _opt(
            "Cases of bottled water",
            "Budget pick",
            "Cheapest way to start today — no prep, but bulky and single-use.",
            "Buy a few 24-packs of 500 mL bottles and rotate them into everyday use.",
            20,
            40,
            25,
        ),
        _opt(
            "Bathtub water storage bladder (≈380 L)",
            "Storm-warning pick",
            "Huge capacity for almost nothing, but only useful if you fill it before the outage.",
            "A food-safe liner you fill in the bathtub when a storm is forecast.",
            25,
            40,
            30,
        ),
    ],
    "food": [
        _opt(
            "Butane camp stove + 8 fuel canisters",
            "Best overall",
            "Fixes the biggest gap — hot food and boiled water without grid power.",
            "Compact single-burner stove. Use only outdoors or in a well-ventilated space.",
            45,
            90,
            50,
        ),
        _opt(
            "Two-week pantry restock",
            "Budget pick",
            "Uses food you already eat, so nothing goes to waste.",
            "Canned meals, peanut butter, oats, crackers and a manual can opener.",
            60,
            150,
            35,
        ),
        _opt(
            "Freeze-dried emergency food bucket",
            "Long-shelf-life pick",
            "25-year shelf life — buy once and forget, but costs more per meal.",
            "Just-add-water meals for one person for about two weeks.",
            100,
            250,
            35,
        ),
    ],
    "power": [
        _opt(
            "Portable power station (≈1000 Wh)",
            "Best overall",
            "Silent and safe indoors — runs phones, lights, a router or a CPAP for a day or more.",
            "A lithium battery unit you charge from the wall now and use when the grid fails.",
            400,
            900,
            100,
        ),
        _opt(
            "Inverter generator (≈2000 W)",
            "Most power",
            "Can run a fridge or furnace blower for days, but must stay outdoors and needs fuel.",
            "Quiet gas generator. Store fuel safely and never run it in a garage.",
            500,
            1100,
            100,
        ),
        _opt(
            "USB power banks + LED lanterns",
            "Budget pick",
            "Covers light and phones only, at a fraction of the price.",
            "Two 20,000 mAh banks and battery LED lanterns for each room.",
            60,
            120,
            50,
        ),
    ],
    "heat": [
        _opt(
            "Indoor-safe propane heater + CO alarm",
            "Best overall",
            "A real grid-free heat source; certified for indoor use with low-oxygen shut-off.",
            "Portable radiant heater with a battery carbon-monoxide alarm. Ventilate as directed.",
            120,
            250,
            60,
        ),
        _opt(
            "Cold-rated sleeping bags (one per person)",
            "Budget pick",
            "No fuel and no CO risk — keeps everyone warm overnight in a cold house.",
            "Bags rated to -10 °C or lower, plus wool blankets for the living area.",
            60,
            200,
            40,
        ),
        _opt(
            "Wood stove or fireplace insert",
            "Long-term upgrade",
            "Heats the whole home for any length of outage, but needs installation and a chimney.",
            "Professionally installed EPA-certified stove with a supply of dry wood.",
            1500,
            4000,
            60,
        ),
    ],
    "communication": [
        _opt(
            "Hand-crank / solar weather radio with USB",
            "Best overall",
            "One device covers emergency broadcasts and tops up a phone.",
            "AM/FM/weather-band radio that charges by crank, solar or batteries.",
            30,
            70,
            75,
        ),
        _opt(
            "20,000 mAh phone power bank",
            "Phone-first pick",
            "Keeps every phone charged for days; no radio, so pair with a car radio.",
            "High-capacity USB-C bank. Keep it topped up through the winter.",
            25,
            60,
            50,
        ),
        _opt(
            "Battery AM/FM radio + spare AA batteries",
            "Budget pick",
            "Cheapest way to stay on emergency broadcasts.",
            "Simple pocket radio and a pack of alkaline batteries.",
            15,
            30,
            50,
        ),
    ],
    "first_aid": [
        _opt(
            "Family first aid kit (200+ pieces)",
            "Best overall",
            "Covers cuts, burns, sprains and medications in one organised bag.",
            "Bandages, gauze, antiseptic, pain relief, cold packs and a guide.",
            35,
            80,
            40,
        ),
        _opt(
            "CPR & first aid course",
            "Skills pick",
            "Training adds points a kit can't — and lasts for years.",
            "A one-day certified course for at least one adult in the household.",
            60,
            150,
            35,
        ),
        _opt(
            "Restock kit for your existing first aid box",
            "Budget pick",
            "Cheapest fix if you already have a kit that's old or half empty.",
            "Replace expired items and top up bandages, gauze and pain relief.",
            15,
            35,
            25,
        ),
    ],
    "medications": [
        _opt(
            "30-day medication reserve",
            "Best overall",
            "Directly closes the gap — ask your pharmacist about an early or vacation refill.",
            "Build a month of essential prescriptions on hand and rotate them.",
            0,
            50,
            60,
        ),
        _opt(
            "Insulated medication cooler",
            "For refrigerated meds",
            "Keeps insulin and similar medication cool for days if the fridge is off.",
            "Evaporative or gel-pack cooler sized for daily doses.",
            20,
            40,
            15,
        ),
        _opt(
            "Pill organiser + printed medication list",
            "Budget pick",
            "Makes doses easy to track in the dark and helps if you need to get a refill elsewhere.",
            "A two-week organiser and a laminated list of medications and doses.",
            10,
            20,
            10,
        ),
    ],
    "misc": [
        _opt(
            "Emergency cash reserve in small bills",
            "Best overall",
            "Card terminals and ATMs go down with the grid — cash still works.",
            "Keep a few hundred dollars in small bills somewhere safe at home.",
            100,
            300,
            33,
        ),
        _opt(
            "Approved jerry can (20 L) of fuel",
            "Vehicle pick",
            "Lets you top up the car when gas stations can't pump.",
            "Store outdoors or in a detached shed and rotate every few months.",
            30,
            60,
            33,
        ),
        _opt(
            "Two-week supply of pet food",
            "For pet owners",
            "Covers your pets for the length of a long outage.",
            "Extra bag or cans of your pets' usual food, plus water bowls.",
            30,
            80,
            34,
        ),
    ],
}


def fallback_recommendations(gaps: list[CategoryScoreResult]) -> list[RecommendationItem]:
    """Static ranked options for gap categories; most urgent category first."""
    items: list[RecommendationItem] = []
    ordered = sorted(
        (g for g in gaps if g.severity in ("critical", "warning")), key=lambda g: g.score
    )
    for priority, gap in enumerate(ordered, start=1):
        for rank, entry in enumerate(FALLBACK_CATALOG.get(gap.category, []), start=1):
            delta = min(entry["impact_score_delta"], max(0.0, 100.0 - gap.score))
            query = entry["product_name"].split("(")[0].strip()
            items.append(
                RecommendationItem(
                    category=gap.category,
                    priority=priority,
                    rank=rank,
                    retailer_links=store_links(query, ["canadian_tire", "amazon"]),
                    **{**entry, "impact_score_delta": delta},
                )
            )
    return items


def normalize_ranks(items: list[RecommendationItem]) -> list[RecommendationItem]:
    """
    Group by category, order categories by urgency (lowest priority number first),
    and renumber each category's options 1..n so ranks are unique and gap-free.
    LLM output often has ties or every option marked 1; break ties by impact, then price.
    """
    groups: dict[str, list[RecommendationItem]] = {}
    for item in items:
        groups.setdefault(item.category, []).append(item)
    ordered_cats = sorted(groups, key=lambda c: (min(i.priority for i in groups[c]), c))
    result: list[RecommendationItem] = []
    for cat_index, cat in enumerate(ordered_cats, start=1):
        options = sorted(
            groups[cat],
            key=lambda i: (i.rank, i.priority, -i.impact_score_delta, i.estimated_price_low),
        )
        for rank, opt in enumerate(options, start=1):
            result.append(opt.model_copy(update={"rank": rank, "priority": cat_index}))
    return result


def _llm_schema() -> dict:
    """JSON schema shown to the LLM — only the fields it should fill in."""
    item = {
        "type": "object",
        "required": [
            "category",
            "product_name",
            "description",
            "estimated_price_low",
            "estimated_price_high",
            "impact_score_delta",
            "hours_added",
            "priority",
            "rank",
            "option_label",
            "why_choose",
            "search_query",
            "stores",
        ],
        "properties": {
            "category": {"type": "string"},
            "product_name": {"type": "string"},
            "description": {"type": "string"},
            "estimated_price_low": {"type": "number"},
            "estimated_price_high": {"type": "number"},
            "impact_score_delta": {"type": "number"},
            "hours_added": {"type": "number"},
            "priority": {"type": "integer"},
            "rank": {"type": "integer"},
            "option_label": {"type": "string"},
            "why_choose": {"type": "string"},
            "search_query": {"type": "string"},
            "stores": {"type": "array", "items": {"type": "string", "enum": list(STORES)}},
        },
    }
    return {
        "type": "object",
        "required": ["recommendations"],
        "properties": {"recommendations": {"type": "array", "items": item}},
    }


def _yes(answers: dict[str, Any], key: str) -> bool:
    return _parse_bool(answers.get(key, False))


def _n(answers: dict[str, Any], key: str) -> str:
    return f"{_parse_float(answers.get(key, 0)):g}"


def _cooking_detail(a: dict[str, Any]) -> str:
    kind = cooking_type(a)
    if kind is None:
        return "none"
    if kind == "gas_range":
        return "gas stove top on the natural gas line (works in an outage, lit with a match)"
    days = cooking_fuel_days(a)
    if days == 0:
        return (
            f"{COOKING_NAMES[kind]} but NO fuel for it, so it can't cook anything — "
            "treat them as having no way to cook until they get fuel"
        )
    return f"{COOKING_NAMES[kind]} with about {days:g} days of fuel"


def _generator_detail(a: dict[str, Any]) -> str:
    if _parse_float(a.get("power_generator_watts", 0)) <= 0:
        return ""
    fuel = generator_fuel(a)
    if fuel == "natural_gas":
        return " running on natural gas from the house line (no refuelling needed)"
    stored = []
    if fuel in ("gasoline", "diesel", "dual_fuel"):
        stored.append(f"{_n(a, 'power_fuel_litres')} L of {'diesel' if fuel == 'diesel' else 'gasoline'}")
    if fuel in ("propane", "dual_fuel"):
        stored.append(f"{_n(a, 'power_propane_tanks')} × 20 lb propane tanks")
    runtime = generator_runtime_hours(a)
    if runtime <= 0:
        return (
            f" ({fuel.replace('_', ' ')}) but NO fuel stored, so it can't run anything — "
            "treat them as having no working generator until they get fuel"
        )
    return (
        f" ({fuel.replace('_', ' ')}; {' and '.join(stored)} stored ≈ {runtime:.0f} hours "
        "of runtime at half load)"
    )


def describe_household(answers: dict[str, Any], household: HouseholdSchema) -> str:
    """What the household already has, in plain words, so the model can build on it."""
    a = answers
    if _yes(a, "water_well"):
        water = "On a well with an electric pump — " + (
            "they CAN run the pump on backup power"
            if _yes(a, "water_well_backup")
            else "NO backup power for the pump, so no running water in an outage"
        )
    else:
        water = "Municipal water (not on a well)"
    filtration = str(a.get("water_filtration_method") or "none")
    heat = []
    kind = heat_source_type(a)
    if kind == "natural_gas":
        heat.append("has a gas fireplace on the natural gas line (works in an outage, unlimited)")
    elif kind is not None:
        days = heat_fuel_days(a)
        heat.append(
            f"has a {HEAT_NAMES[kind]} with about {days:g} days of {HEAT_FUEL_NAMES[kind]}"
            if days
            else f"has a {HEAT_NAMES[kind]} but NO {HEAT_FUEL_NAMES[kind]}, so it can't heat "
            "anything — treat them as having no fuel-burning heat until they get fuel"
        )
    if _yes(a, "heat_powered_source"):
        heat.append(
            "has a heat source that NEEDS electricity (pellet stove, furnace blower or boiler pump)"
        )
    if not heat:
        heat.append("no heat source that works in an outage")
    heat.append(
        "spare blankets/sleeping bags: " + ("yes" if _yes(a, "heat_spare_blankets") else "no")
    )
    heat.append(
        "cold-weather clothing for all: "
        + ("yes" if _yes(a, "heat_cold_weather_clothing") else "no")
    )

    meds = "no regular prescription medication"
    if _yes(a, "medications_required"):
        meds = f"needs regular prescription medication, {_n(a, 'medications_days_supply')} days on hand"
    lines = [
        f"- Water: {water}. {_n(a, 'water_litres_stored')} L stored. Filtration: {filtration}.",
        f"- Food: {_n(a, 'food_days_stored')} days of non-perishable food. "
        f"Way to cook without power: {_cooking_detail(a)}.",
        f"- Backup power: battery/power station {_n(a, 'power_battery_wh')} Wh, generator "
        f"{_n(a, 'power_generator_watts')} W{_generator_detail(a)}, solar panels "
        f"{'yes' if _yes(a, 'power_solar_panels') else 'no'}. Natural gas line to the house: "
        f"{'yes' if _yes(a, 'power_natural_gas_line') else 'no'}.",
        f"- Heat: {'; '.join(heat)}.",
        f"- Communication: battery/crank radio {'yes' if _yes(a, 'comm_battery_radio') else 'no'}, "
        f"phone power bank {'yes' if _yes(a, 'comm_phone_power_bank') else 'no'} "
        f"({_n(a, 'comm_phone_days')} days of phone charge).",
        f"- First aid: kit {'yes' if _yes(a, 'first_aid_kit_present') else 'no'}, CPR-trained adult "
        f"{'yes' if _yes(a, 'first_aid_cpr_trained') else 'no'}, kit last restocked "
        f"{a.get('first_aid_restock_date') or 'unknown'}.",
        f"- Medical: {meds}; powered medical device (CPAP, oxygen, etc.): "
        f"{'YES' if _yes(a, 'medications_power_device') else 'no'}.",
        f"- Other: {household.pets} pet(s)"
        + (f" with {_n(a, 'misc_pet_food_days')} days of pet food" if household.pets else "")
        + f", vehicle fuel {_n(a, 'misc_vehicle_fuel_pct')}%, ${_n(a, 'misc_cash_on_hand')} cash at home.",
    ]
    return "\n".join(lines)


def build_llm_prompt(
    household: HouseholdSchema,
    gaps: list[CategoryScoreResult],
    answers: dict[str, Any] | None = None,
) -> str:
    """Build the full prompt sent to the LLM."""
    answers = answers or {}
    gap_lines = "\n".join(
        f"- {g.category} (score {g.score:.0f}/100, {g.severity}): {g.gap_summary or 'gap identified'}"
        for g in gaps
    )
    endurance = estimate_endurance(answers, household)
    survival_lines = "\n".join(
        f"- {f.label}: lasts {format_duration(f.hours)} — {f.note}" for f in endurance.factors
    )
    people = household.adults + household.children
    return f"""You are an emergency preparedness expert in Canada helping ONE specific household
get ready for a multi-day winter ice-storm power outage. Generic advice is useless to them:
every recommendation must be specific to what they already have and what they are missing.

Household: {household.display_name}, {household.city_region}
Members: {household.adults} adult(s), {household.children} child(ren), {household.pets} pet(s)
({people} people; plan water at 4 L per person per day, pets count as half a person)

What they already have (from their assessment):
{describe_household(answers, household) if answers else "- (answers not available)"}

How long they could manage without power today (goal: at least 72 hours):
{survival_lines}
Overall: about {format_duration(endurance.hours)}.

Gaps to close (categories scoring below 70/100):
{gap_lines}

Use these exact values for each item's "category" field: {", ".join(sorted({g.category for g in gaps})) or "none"}.

For EACH gap category, give 2 or 3 ALTERNATIVE ways to close that gap (they would pick one),
ranked best first.

Make them specific:
- Name real products sold in Canada, with brand and model where it matters
  (e.g. "EcoFlow DELTA 2 (1024 Wh)", "Reliance Aqua-Tainer 26 L"), not generic categories.
- Size the quantity to THIS household and put it in product_name, e.g.
  "3 × Reliance Aqua-Tainer 26 L (78 L)". Prices cover the full quantity.
- Build on what they own. Examples: a generator they already have → transfer switch or
  inlet/interlock kit (installed by a licensed electrician), not another generator;
  a generator is only as good as its fuel → if it has under ~72 hours of fuel, size the fix
  to their generator (CSA fuel cans plus stabilizer for gasoline, propane tanks, a dual-fuel
  conversion kit since propane stores for years, or — if they have a natural gas line — a
  natural-gas conversion kit or standby generator so it never needs refuelling); a pellet stove or furnace that needs power → backup sized to run it;
  a well with no pump backup → a way to power the pump, compared against storing water;
  a powered medical device → a power station sized for several nights of it.
- Never recommend something they already have, and don't make the options three sizes of the
  same thing — make each option a genuinely different approach or price point.
- When an action closes the gap better than a purchase (CPR course, early prescription refill,
  keeping the tank half full), recommend the action with its real cost (can be 0).
- Safety: generators and fuel-burning heaters run outdoors only; never suggest heating
  indoors with BBQs, camp stoves or outdoor heaters; pair any fuel-burning item with a CO alarm.

Fields:
- "description": 1-2 sentences on how this closes THEIR gap, with numbers for their household
  (e.g. "78 L covers {people} people for about 5 days").
- "why_choose": ONE sentence on the trade-off versus the other options in this category.
- "option_label": 2-3 words that set it apart ("Best overall", "Budget pick", "Most runtime",
  "Long-term fix"). Never repeat a label within a category.
- "estimated_price_low"/"estimated_price_high": realistic Canadian retail prices in CAD.
- "hours_added": estimated hours this adds to their time without power for water, food, heat
  or medical (0 for categories that don't affect survival time). Use the numbers above.
- "impact_score_delta": how many points this option raises that category's score (shown
  above as "score N/100"). The score can't pass 100, so an option that fully closes the gap
  is exactly 100 minus the current score; options that only partly close it score less.
- "priority": urgency of the CATEGORY (1 = most urgent; life-safety gaps first). All options
  in a category share it.
- "rank": 1 = best overall, then 2, 3. No ties within a category.
- "search_query": 2-6 words a shopper would type into a store's search box for this item.
- "stores": up to 3 of {", ".join(STORES)} that actually carry it
  ("red_cross" only for first-aid/CPR training); [] for actions that aren't purchases.

Return ONLY valid JSON matching this schema, with no text outside the JSON:

{json.dumps(_llm_schema(), indent=2)}"""


def add_score_impact(
    items: list[RecommendationItem],
    scores: list[CategoryScoreResult],
) -> list[RecommendationItem]:
    """
    Pure function. Turns each option's estimated category gain into what the user sees:
    its category score before → after (capped at 100) and the overall readiness score
    before → after, using the real weighted average.
    """
    current = {s.category: s.score for s in scores}
    overall_before = calculate_overall_score(scores)
    result = []
    for item in items:
        before = current.get(item.category)
        if before is None:
            result.append(item)
            continue
        after = min(100.0, before + max(0.0, item.impact_score_delta))
        result.append(
            item.model_copy(
                update={
                    "score_before": before,
                    "score_after": after,
                    "overall_before": overall_before,
                    "overall_after": overall_with(scores, {item.category: after}),
                }
            )
        )
    return result


def overall_with(scores: list[CategoryScoreResult], changes: dict[str, float]) -> float:
    """Overall readiness if some category scores changed."""
    return calculate_overall_score(
        [s.model_copy(update={"score": changes.get(s.category, s.score)}) for s in scores]
    )


def filter_by_budget(
    recommendations: list[RecommendationItem],
    budget: float,
) -> list[RecommendationItem]:
    """
    Pure function. Options within a category are alternatives, so the plan buys one per
    category: working through categories by urgency, pick the best-ranked option whose
    estimated_price_low fits the remaining budget (in_plan=True). Other options in that
    category stay `affordable` if they could be swapped in for the chosen one.
    Returns the full list (never truncated), grouped by category and ranked.
    """
    ranked = normalize_ranks(recommendations)
    remaining = budget
    result: list[RecommendationItem] = []
    i = 0
    while i < len(ranked):
        cat = ranked[i].category
        group = []
        while i < len(ranked) and ranked[i].category == cat:
            group.append(ranked[i])
            i += 1
        available = remaining
        chosen = next((o for o in group if o.estimated_price_low <= available), None)
        if chosen is not None:
            remaining -= chosen.estimated_price_low
        for opt in group:
            result.append(
                opt.model_copy(
                    update={
                        "in_plan": opt is chosen,
                        "affordable": opt.estimated_price_low <= available,
                    }
                )
            )
    return result


async def generate_recommendations(
    assessment_id: int,
    household: HouseholdSchema,
    category_scores: list[CategoryScoreResult],
    db: AsyncSession,
    answers: dict[str, Any] | None = None,
) -> list[RecommendationItem]:
    """
    Full pipeline: build prompt → LLM → validate → store search links → persist to DB.
    Returns list of RecommendationItem ([] when there are no gaps).
    Raises RecommendationGenerationError when the LLM is unavailable or keeps failing.
    """
    gaps = [cs for cs in category_scores if cs.severity in ("critical", "warning")]
    if not gaps:
        logger.info("No gaps for assessment %d — skipping recommendation generation", assessment_id)
        return []

    prompt = build_llm_prompt(household, gaps, answers)

    # Try LLM with one retry
    llm_response: LLMRecommendationResponse | None = None
    try:
        client = get_openrouter_client()
    except RuntimeError as exc:
        logger.warning("OpenRouter client unavailable: %s", exc)
        raise RecommendationGenerationError(str(exc)) from exc

    for attempt in range(2):
        try:
            llm_response = await chat_completion(client, prompt, LLMRecommendationResponse)
            break
        except LLMParseError as exc:
            logger.warning("LLM parse attempt %d failed: %s", attempt + 1, exc)
            if attempt == 1:
                logger.error(
                    "LLM generation failed after 2 attempts for assessment %d", assessment_id
                )
                raise RecommendationGenerationError(str(exc)) from exc

    if llm_response is None or not llm_response.recommendations:
        raise RecommendationGenerationError("The AI service returned no recommendations")

    gap_keys = {g.category for g in gaps}
    items = [
        item
        if item.category in gap_keys
        else item.model_copy(update={"category": _match_category(item.category, gap_keys)})
        for item in llm_response.recommendations
    ]

    items = normalize_ranks(items)

    items = [
        item.model_copy(update={"retailer_links": store_links(item.search_query, item.stores)})
        for item in items
    ]

    # Persist to database
    for item in items:
        rec = Recommendation(
            assessment_id=assessment_id,
            category=item.category,
            product_name=item.product_name,
            description=item.description,
            estimated_price_low=item.estimated_price_low,
            estimated_price_high=item.estimated_price_high,
            impact_score_delta=item.impact_score_delta,
            priority=item.priority,
            rank_in_category=item.rank,
            option_label=(item.option_label or "")[:60] or None,
            why_choose=(item.why_choose or "")[:500] or None,
            hours_added=item.hours_added or None,
            retailer_links=json.dumps([rl.model_dump() for rl in item.retailer_links]),
        )
        db.add(rec)
    await db.flush()

    logger.info("Generated %d recommendations for assessment %d", len(items), assessment_id)
    return items


def _match_category(value: str, gap_keys: set[str]) -> str:
    """Map a loosely-named LLM category (e.g. 'Water Supply') back to a category key."""
    v = value.lower().replace("&", "and")
    for key in gap_keys:
        if key.replace("_", " ") in v or key in v:
            return key
    aliases = {
        "comm": "communication",
        "medic": "medications",
        "aid": "first_aid",
        "pet": "misc",
        "vehicle": "misc",
        "financ": "misc",
        "warm": "heat",
    }
    for frag, key in aliases.items():
        if frag in v:
            return key
    return value
