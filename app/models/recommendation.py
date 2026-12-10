from datetime import datetime

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class Recommendation(Base):
    __tablename__ = "recommendations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    assessment_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("assessments.id"), nullable=False
    )
    category: Mapped[str] = mapped_column(String(50), nullable=False)
    product_name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    estimated_price_low: Mapped[float] = mapped_column(Float, nullable=False)
    estimated_price_high: Mapped[float] = mapped_column(Float, nullable=False)
    impact_score_delta: Mapped[float] = mapped_column(Float, nullable=False)
    priority: Mapped[int] = mapped_column(Integer, nullable=False)
    rank_in_category: Mapped[int | None] = mapped_column(Integer, nullable=True)
    option_label: Mapped[str | None] = mapped_column(String(60), nullable=True)
    why_choose: Mapped[str | None] = mapped_column(String(500), nullable=True)
    hours_added: Mapped[float | None] = mapped_column(Float, nullable=True)
    # Set when the household's answers changed after these were generated.
    outdated: Mapped[bool | None] = mapped_column(Boolean, nullable=True, default=False)
    retailer_links: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=func.now()
    )

    assessment: Mapped["Assessment"] = relationship(
        "Assessment", back_populates="recommendations"
    )
