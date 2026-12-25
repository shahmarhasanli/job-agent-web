"""guided start and AI cost"""

import sqlalchemy as sa
from alembic import op

from migrations.security import owned, shared

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

TIME = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.add_column("profile_facts", sa.Column("in_cv", sa.Boolean(), nullable=False, server_default=sa.true()))
    op.alter_column("profile_facts", "in_cv", server_default=None)
    op.create_table(
        "guides",
        sa.Column("id", sa.Integer(), sa.Identity(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("reading_since", TIME),
        sa.Column("problem", sa.String(20), nullable=False),
        sa.Column("unclear", sa.JSON(), nullable=False),
        sa.Column("suggestion", sa.JSON(), nullable=False),
        sa.Column("skipped", sa.JSON(), nullable=False),
        sa.UniqueConstraint("user_id"),
    )
    op.create_table(
        "llm_usage",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL"), index=True),
        sa.Column("at", TIME, nullable=False, index=True),
        sa.Column("purpose", sa.String(30), nullable=False),
        sa.Column("model", sa.String(60), nullable=False),
        sa.Column("finished", sa.Boolean(), nullable=False),
        sa.Column("input_tokens", sa.Integer(), nullable=False),
        sa.Column("output_tokens", sa.Integer(), nullable=False),
        sa.Column("cache_read_tokens", sa.Integer(), nullable=False),
        sa.Column("cache_write_tokens", sa.Integer(), nullable=False),
        sa.Column("cost_usd", sa.Float(), nullable=False),
    )
    op.create_table(
        "settings",
        sa.Column("key", sa.String(60), primary_key=True),
        sa.Column("value", sa.String(200), nullable=False),
    )
    owned("guides")
    shared("llm_usage")
    shared("settings")


def downgrade() -> None:
    op.drop_table("settings")
    op.drop_table("llm_usage")
    op.drop_table("guides")
    op.drop_column("profile_facts", "in_cv")
