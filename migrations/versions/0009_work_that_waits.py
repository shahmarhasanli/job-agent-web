"""work that tries again by itself, and AI runs that are continued after a restart

The defaults stay: during a release the old version still adds rows without these columns.
"""

import sqlalchemy as sa
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("tasks", sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("tasks", sa.Column("crashes", sa.Integer(), nullable=False, server_default="0"))
    op.add_column(
        "tasks", sa.Column("due_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now())
    )
    op.add_column("llm_usage", sa.Column("task_id", sa.Integer(), nullable=True))
    op.add_column("llm_usage", sa.Column("input_key", sa.String(64), nullable=True))
    op.create_index(op.f("ix_llm_usage_input_key"), "llm_usage", ["input_key"])


def downgrade() -> None:
    op.drop_index(op.f("ix_llm_usage_input_key"), table_name="llm_usage")
    op.drop_column("llm_usage", "input_key")
    op.drop_column("llm_usage", "task_id")
    op.drop_column("tasks", "due_at")
    op.drop_column("tasks", "crashes")
    op.drop_column("tasks", "attempts")
