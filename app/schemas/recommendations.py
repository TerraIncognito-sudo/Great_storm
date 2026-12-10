from pydantic import BaseModel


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
    priority: int
    retailer_links: list[RetailerLink] = []
    affordable: bool = True


class LLMRecommendationResponse(BaseModel):
    recommendations: list[RecommendationItem]
