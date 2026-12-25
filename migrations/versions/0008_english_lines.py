"""an English version of each line of a profile, and whether the person confirmed it"""

import sqlalchemy as sa
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("profile_facts", sa.Column("english", sa.JSON(none_as_null=True), nullable=True))
    op.add_column("profile_facts", sa.Column("english_ok", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.alter_column("profile_facts", "english_ok", server_default=None)


def downgrade() -> None:
    op.drop_column("profile_facts", "english_ok")
    op.drop_column("profile_facts", "english")
