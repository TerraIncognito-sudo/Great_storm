import asyncio
import json
import logging

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.recommendation import Recommendation
from app.schemas.assessment import CategoryScoreResult
from app.schemas.households import HouseholdSchema
from app.schemas.recommendations import LLMRecommendationResponse, RecommendationItem
from app.services.llm_client import LLMParseError, chat_completion, get_openrouter_client
from app.services.search_client import get_tavily_client, search_retailer_links

logger = logging.getLogger(__name__)


class RecommendationGenerationError(Exception):
    """Raised when the LLM could not produce recommendations (missing key, API down, bad JSON)."""


# Baseline options shown when the LLM is unavailable (AC-06-6). Prices are rough USD ranges.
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
        _opt("Stackable water containers (4 × 20 L)", "Best overall",
             "Reusable, refillable and stores a full week for a family in a closet corner.",
             "Food-grade jugs with spigots. Fill from the tap and refresh every 6 months.",
             60, 110, 40),
        _opt("Cases of bottled water", "Budget pick",
             "Cheapest way to start today — no prep, but bulky and single-use.",
             "Buy a few 24-packs of 500 mL bottles and rotate them into everyday use.",
             20, 40, 25),
        _opt("Bathtub water storage bladder (≈380 L)", "Storm-warning pick",
             "Huge capacity for almost nothing, but only useful if you fill it before the outage.",
             "A food-safe liner you fill in the bathtub when a storm is forecast.",
             25, 40, 30),
    ],
    "food": [
        _opt("Butane camp stove + 8 fuel canisters", "Best overall",
             "Fixes the biggest gap — hot food and boiled water without grid power.",
             "Compact single-burner stove. Use only outdoors or in a well-ventilated space.",
             45, 90, 50),
        _opt("Two-week pantry restock", "Budget pick",
             "Uses food you already eat, so nothing goes to waste.",
             "Canned meals, peanut butter, oats, crackers and a manual can opener.",
             60, 150, 35),
        _opt("Freeze-dried emergency food bucket", "Long-shelf-life pick",
             "25-year shelf life — buy once and forget, but costs more per meal.",
             "Just-add-water meals for one person for about two weeks.",
             100, 250, 35),
    ],
    "power": [
        _opt("Portable power station (≈1000 Wh)", "Best overall",
             "Silent and safe indoors — runs phones, lights, a router or a CPAP for a day or more.",
             "A lithium battery unit you charge from the wall now and use when the grid fails.",
             400, 900, 100),
        _opt("Inverter generator (≈2000 W)", "Most power",
             "Can run a fridge or furnace blower for days, but must stay outdoors and needs fuel.",
             "Quiet gas generator. Store fuel safely and never run it in a garage.",
             500, 1100, 100),
        _opt("USB power banks + LED lanterns", "Budget pick",
             "Covers light and phones only, at a fraction of the price.",
             "Two 20,000 mAh banks and battery LED lanterns for each room.",
             60, 120, 50),
    ],
    "heat": [
        _opt("Indoor-safe propane heater + CO alarm", "Best overall",
             "A real grid-free heat source; certified for indoor use with low-oxygen shut-off.",
             "Portable radiant heater with a battery carbon-monoxide alarm. Ventilate as directed.",
             120, 250, 60),
        _opt("Cold-rated sleeping bags (one per person)", "Budget pick",
             "No fuel and no CO risk — keeps everyone warm overnight in a cold house.",
             "Bags rated to -10 °C or lower, plus wool blankets for the living area.",
             60, 200, 40),
        _opt("Wood stove or fireplace insert", "Long-term upgrade",
             "Heats the whole home for any length of outage, but needs installation and a chimney.",
             "Professionally installed EPA-certified stove with a supply of dry wood.",
             1500, 4000, 60),
    ],
    "communication": [
        _opt("Hand-crank / solar weather radio with USB", "Best overall",
             "One device covers emergency broadcasts and tops up a phone.",
             "AM/FM/weather-band radio that charges by crank, solar or batteries.",
             30, 70, 75),
        _opt("20,000 mAh phone power bank", "Phone-first pick",
             "Keeps every phone charged for days; no radio, so pair with a car radio.",
             "High-capacity USB-C bank. Keep it topped up through the winter.",
             25, 60, 50),
        _opt("Battery AM/FM radio + spare AA batteries", "Budget pick",
             "Cheapest way to stay on emergency broadcasts.",
             "Simple pocket radio and a pack of alkaline batteries.",
             15, 30, 50),
    ],
    "first_aid": [
        _opt("Family first aid kit (200+ pieces)", "Best overall",
             "Covers cuts, burns, sprains and medications in one organised bag.",
             "Bandages, gauze, antiseptic, pain relief, cold packs and a guide.",
             35, 80, 40),
        _opt("CPR & first aid course", "Skills pick",
             "Training adds points a kit can't — and lasts for years.",
             "A one-day certified course for at least one adult in the household.",
             60, 150, 35),
        _opt("Restock kit for your existing first aid box", "Budget pick",
             "Cheapest fix if you already have a kit that's old or half empty.",
             "Replace expired items and top up bandages, gauze and pain relief.",
             15, 35, 25),
    ],
    "medications": [
        _opt("30-day medication reserve", "Best overall",
             "Directly closes the gap — ask your pharmacist about an early or vacation refill.",
             "Build a month of essential prescriptions on hand and rotate them.",
             0, 50, 60),
        _opt("Insulated medication cooler", "For refrigerated meds",
             "Keeps insulin and similar medication cool for days if the fridge is off.",
             "Evaporative or gel-pack cooler sized for daily doses.",
             20, 40, 15),
        _opt("Pill organiser + printed medication list", "Budget pick",
             "Makes doses easy to track in the dark and helps if you need to get a refill elsewhere.",
             "A two-week organiser and a laminated list of medications and doses.",
             10, 20, 10),
    ],
    "misc": [
        _opt("Emergency cash reserve in small bills", "Best overall",
             "Card terminals and ATMs go down with the grid — cash still works.",
             "Keep a few hundred dollars in small bills somewhere safe at home.",
             100, 300, 33),
        _opt("Approved jerry can (20 L) of fuel", "Vehicle pick",
             "Lets you top up the car when gas stations can't pump.",
             "Store outdoors or in a detached shed and rotate every few months.",
             30, 60, 33),
        _opt("Two-week supply of pet food", "For pet owners",
             "Covers your pets for the length of a long outage.",
             "Extra bag or cans of your pets' usual food, plus water bowls.",
             30, 80, 34),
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
            items.append(
                RecommendationItem(
                    category=gap.category,
                    priority=priority,
                    rank=rank,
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
            "category", "product_name", "description", "estimated_price_low",
            "estimated_price_high", "impact_score_delta", "priority", "rank",
            "option_label", "why_choose",
        ],
        "properties": {
            "category": {"type": "string"},
            "product_name": {"type": "string"},
            "description": {"type": "string"},
            "estimated_price_low": {"type": "number"},
            "estimated_price_high": {"type": "number"},
            "impact_score_delta": {"type": "number"},
            "priority": {"type": "integer"},
            "rank": {"type": "integer"},
            "option_label": {"type": "string"},
            "why_choose": {"type": "string"},
        },
    }
    return {
        "type": "object",
        "required": ["recommendations"],
        "properties": {"recommendations": {"type": "array", "items": item}},
    }


def build_llm_prompt(
    household: HouseholdSchema,
    gaps: list[CategoryScoreResult],
) -> str:
    """Build the full prompt sent to the LLM."""
    gap_lines = "\n".join(
        f"- {g.category} (score {g.score:.0f}/100, {g.severity}): {g.gap_summary or 'gap identified'}"
        for g in gaps
    )
    return f"""You are an emergency preparedness expert helping a household prepare for an extended power outage.

Household profile:
- Name: {household.display_name}
- Location: {household.city_region}
- Members: {household.adults} adult(s), {household.children} child(ren), {household.pets} pet(s)

Identified preparedness gaps (categories scoring below 70/100):
{gap_lines}

Use these exact values for each item's "category" field: {", ".join(sorted({g.category for g in gaps})) or "none"}.

Your task: for EACH gap category, recommend 2 or 3 ALTERNATIVE products that each close
that same gap (the household would buy one of them), ranked best first.

Requirements:
- Tailor recommendations to the household size and location ({household.city_region})
- Only recommend things that help during an extended winter power outage
- Include realistic estimated prices in USD
- "priority": urgency of the CATEGORY (1 = most urgent; life-safety gaps first).
  All options in the same category share the same priority.
- "rank": position among that category's options: 1 = best overall, then 2, 3. No ties.
- "option_label": 2-3 word label that makes the options in a category clearly different,
  e.g. "Best overall", "Budget pick", "Most power", "Long-term upgrade". Never repeat a
  label within a category.
- "why_choose": ONE sentence explaining the trade-off versus the other options
  (price, capacity, safety, convenience).
- "impact_score_delta": estimated score improvement for that category (0-100) if bought.
- Return ONLY valid JSON matching this schema:

{json.dumps(_llm_schema(), indent=2)}

Important: Return a JSON object with a "recommendations" array. Do not include any text outside the JSON."""


async def enrich_with_retailer_links(
    recommendations: list[RecommendationItem],
    city_region: str,
) -> list[RecommendationItem]:
    """Enrich each recommendation with up to 3 retailer links from Tavily."""
    try:
        client = get_tavily_client()
    except RuntimeError as exc:
        logger.warning("Tavily client unavailable: %s", exc)
        return recommendations

    city = city_region.split(",")[0].strip()
    results = await asyncio.gather(
        *(
            search_retailer_links(client, f"{rec.product_name} buy {city}", max_results=3)
            for rec in recommendations
        )
    )
    return [
        rec.model_copy(update={"retailer_links": links})
        for rec, links in zip(recommendations, results)
    ]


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
) -> list[RecommendationItem]:
    """
    Full pipeline: build prompt → LLM → validate → Tavily enrichment → persist to DB.
    Returns list of RecommendationItem ([] when there are no gaps).
    Raises RecommendationGenerationError when the LLM is unavailable or keeps failing.
    """
    gaps = [cs for cs in category_scores if cs.severity in ("critical", "warning")]
    if not gaps:
        logger.info("No gaps for assessment %d — skipping recommendation generation", assessment_id)
        return []

    prompt = build_llm_prompt(household, gaps)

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

    # Enrich with retailer links
    items = await enrich_with_retailer_links(items, household.city_region)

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
