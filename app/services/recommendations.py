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


def build_llm_prompt(
    household: HouseholdSchema,
    gaps: list[CategoryScoreResult],
) -> str:
    """Build the full prompt sent to the LLM."""
    gap_lines = "\n".join(
        f"- {g.category} (score {g.score:.0f}/100, {g.severity}): {g.gap_summary or 'gap identified'}"
        for g in gaps
    )
    schema = LLMRecommendationResponse.model_json_schema()

    return f"""You are an emergency preparedness expert helping a household prepare for an extended power outage.

Household profile:
- Name: {household.display_name}
- Location: {household.city_region}
- Members: {household.adults} adult(s), {household.children} child(ren), {household.pets} pet(s)

Identified preparedness gaps (categories scoring below 70/100):
{gap_lines}

Your task: Generate specific product purchase recommendations to address these gaps.

Requirements:
- Tailor recommendations to the household size and location ({household.city_region})
- Include realistic estimated prices in USD
- Assign priority 1 (highest) to items that address life-safety gaps first
- For each item, estimate the score improvement (impact_score_delta) from 0–30
- Return ONLY valid JSON matching this exact schema:

{json.dumps(schema, indent=2)}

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
    enriched = []
    for rec in recommendations:
        query = f"{rec.product_name} buy {city}"
        links = await search_retailer_links(client, query, max_results=3)
        enriched.append(rec.model_copy(update={"retailer_links": links}))
    return enriched


def filter_by_budget(
    recommendations: list[RecommendationItem],
    budget: float,
) -> list[RecommendationItem]:
    """
    Sort by priority ascending, mark affordable until budget exhausted.
    Returns full list (never truncated).
    """
    sorted_recs = sorted(recommendations, key=lambda r: r.priority)
    cumulative = 0.0
    result = []
    for rec in sorted_recs:
        if cumulative + rec.estimated_price_low <= budget:
            result.append(rec.model_copy(update={"affordable": True}))
            cumulative += rec.estimated_price_low
        else:
            result.append(rec.model_copy(update={"affordable": False}))
    return result


async def generate_recommendations(
    assessment_id: int,
    household: HouseholdSchema,
    category_scores: list[CategoryScoreResult],
    db: AsyncSession,
) -> list[RecommendationItem]:
    """
    Full pipeline: build prompt → LLM → validate → Tavily enrichment → persist to DB.
    Returns list of RecommendationItem.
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
        logger.error("OpenRouter client unavailable: %s", exc)
        return []

    for attempt in range(2):
        try:
            llm_response = await chat_completion(client, prompt, LLMRecommendationResponse)
            break
        except LLMParseError as exc:
            logger.warning("LLM parse attempt %d failed: %s", attempt + 1, exc)
            if attempt == 1:
                logger.error("LLM generation failed after 2 attempts for assessment %d", assessment_id)
                return []

    if llm_response is None:
        return []

    items = llm_response.recommendations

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
            retailer_links=json.dumps([rl.model_dump() for rl in item.retailer_links]),
        )
        db.add(rec)
    await db.flush()

    logger.info(
        "Generated %d recommendations for assessment %d", len(items), assessment_id
    )
    return items
