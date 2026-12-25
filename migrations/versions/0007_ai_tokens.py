"""AI use in tokens instead of dollars: a price depends on the model, which the ShahAgent workspace decides"""

import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None

COUNTS = ("input_tokens", "output_tokens", "cache_read_tokens", "cache_write_tokens")


def upgrade() -> None:
    op.add_column("llm_usage", sa.Column("tokens", sa.BigInteger(), nullable=False, server_default="0"))
    op.execute(f"UPDATE llm_usage SET tokens = {' + '.join(COUNTS)}")
    op.alter_column("llm_usage", "tokens", server_default=None)
    for column in ("model", "cost_usd", *COUNTS):
        op.drop_column("llm_usage", column)


def downgrade() -> None:
    op.add_column("llm_usage", sa.Column("model", sa.String(60), nullable=False, server_default=""))
    op.add_column("llm_usage", sa.Column("cost_usd", sa.Float(), nullable=False, server_default="0"))
    for column in COUNTS:
        op.add_column("llm_usage", sa.Column(column, sa.Integer(), nullable=False, server_default="0"))
    for column in ("model", "cost_usd", *COUNTS):
        op.alter_column("llm_usage", column, server_default=None)
    op.drop_column("llm_usage", "tokens")
