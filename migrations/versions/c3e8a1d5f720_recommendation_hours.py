"""recommendation hours_added

Revision ID: c3e8a1d5f720
Revises: b7d2e4f1a903
Create Date: 2026-12-10

"""
import sqlalchemy as sa
from alembic import op

revision = "c3e8a1d5f720"
down_revision = "b7d2e4f1a903"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("recommendations") as batch:
        batch.add_column(sa.Column("hours_added", sa.Float(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("recommendations") as batch:
        batch.drop_column("hours_added")
