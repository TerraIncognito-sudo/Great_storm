from pydantic import BaseModel, Field


class RetailerLink(BaseModel):
    title: str
    url: str


class RecommendationItem(BaseModel):
    category: str
    product_name: str
    description: str
    estimated_price_low: float
    estimated_price_high: float
    impact_score_delta: float
    # Category urgency: 1 = most urgent category. Options in the same category share it.
    priority: int
    # Rank among the alternative options for this category: 1 = top pick.
    rank: int = Field(default=1, ge=1)
    # Short distinct label, e.g. "Best overall", "Budget pick", "Upgrade pick".
    option_label: str | None = None
    # One sentence on what sets this option apart from the others in its category.
    why_choose: str | None = None
    retailer_links: list[RetailerLink] = []
    affordable: bool = True  # Set by filter_by_budget
    in_plan: bool = False  # Set by filter_by_budget: the option chosen for its category


class LLMRecommendationResponse(BaseModel):
    recommendations: list[RecommendationItem]
