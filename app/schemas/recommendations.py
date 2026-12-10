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
    # Estimated hours this adds to how long the household can last without power.
    hours_added: float = Field(default=0, ge=0)
    # Short store search query and which stores carry it; turned into links by store_links.
    search_query: str | None = None
    stores: list[str] = []
    retailer_links: list[RetailerLink] = []
    # Set by the app (not the model) for display: this category's score and the overall
    # readiness score before and after buying this option.
    score_before: float | None = None
    score_after: float | None = None
    overall_before: float | None = None
    overall_after: float | None = None
    affordable: bool = True  # Set by filter_by_budget
    in_plan: bool = False  # Set by filter_by_budget: the option chosen for its category


class LLMRecommendationResponse(BaseModel):
    recommendations: list[RecommendationItem]
