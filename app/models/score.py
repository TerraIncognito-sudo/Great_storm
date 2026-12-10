from sqlalchemy import Float, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class CategoryScore(Base):
    __tablename__ = "category_scores"
    __table_args__ = (UniqueConstraint("assessment_id", "category"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    assessment_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("assessments.id"), nullable=False
    )
    category: Mapped[str] = mapped_column(String(50), nullable=False)
    score: Mapped[float] = mapped_column(Float, nullable=False)
    severity: Mapped[str] = mapped_column(String(10), nullable=False)
    gap_summary: Mapped[str | None] = mapped_column(String(500), nullable=True)

    assessment: Mapped["Assessment"] = relationship("Assessment", back_populates="scores")
