"""ranked options per category on recommendations

Revision ID: b7d2e4f1a903
Revises: 69416c6ac588
Create Date: 2026-12-10
"""
import sqlalchemy as sa
from alembic import op

revision = "b7d2e4f1a903"
down_revision = "69416c6ac588"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("recommendations") as batch:
        batch.add_column(sa.Column("rank_in_category", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("option_label", sa.String(length=60), nullable=True))
        batch.add_column(sa.Column("why_choose", sa.String(length=500), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("recommendations") as batch:
        batch.drop_column("why_choose")
        batch.drop_column("option_label")
        batch.drop_column("rank_in_category")
