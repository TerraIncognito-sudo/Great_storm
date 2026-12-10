"""recommendation outdated flag

Revision ID: d9f4b2c6e811
Revises: c3e8a1d5f720
Create Date: 2026-12-10

"""
import sqlalchemy as sa
from alembic import op

revision = "d9f4b2c6e811"
down_revision = "c3e8a1d5f720"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("recommendations") as batch:
        batch.add_column(sa.Column("outdated", sa.Boolean(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("recommendations") as batch:
        batch.drop_column("outdated")
