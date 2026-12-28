"""how long AI runs took and how they ended

The default stays: during a release the old version still adds rows without this column.
"""

import sqlalchemy as sa
from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("llm_usage", sa.Column("seconds", sa.Integer(), nullable=True))
    op.add_column("llm_usage", sa.Column("outcome", sa.String(15), nullable=False, server_default=""))


def downgrade() -> None:
    op.drop_column("llm_usage", "outcome")
    op.drop_column("llm_usage", "seconds")
