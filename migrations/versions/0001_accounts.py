"""accounts and personal data"""

import sqlalchemy as sa
from alembic import op

from migrations.security import owned, shared

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

TIME = sa.DateTime(timezone=True)


def owner() -> list:
    return [
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("updated_at", TIME, nullable=False),
    ]


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("email", sa.String(320), nullable=False, unique=True),
        sa.Column("google_id", sa.String(255), unique=True),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("language", sa.String(5), nullable=False),
        sa.Column("created_at", TIME, nullable=False),
    )
    op.create_table(
        "login_codes",
        sa.Column("email_hash", sa.String(64), primary_key=True),
        sa.Column("code_hash", sa.String(64), nullable=False),
        sa.Column("expires_at", TIME, nullable=False, index=True),
        sa.Column("tries", sa.Integer(), nullable=False),
    )
    op.create_table(
        "sessions",
        sa.Column("token_hash", sa.String(64), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("created_at", TIME, nullable=False),
        sa.Column("expires_at", TIME, nullable=False, index=True),
    )
    op.create_table(
        "rate_limits",
        sa.Column("key", sa.String(64), primary_key=True),
        sa.Column("expires_at", TIME, nullable=False, index=True),
        sa.Column("count", sa.Integer(), nullable=False),
    )
    op.create_table(
        "profile_facts",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("parent_id", sa.Uuid(), index=True),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("label", sa.String(200), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("organization", sa.String(300), nullable=False),
        sa.Column("start", sa.String(40), nullable=False),
        sa.Column("end", sa.String(40), nullable=False),
        *owner(),
        sa.UniqueConstraint("user_id", "id"),
        sa.ForeignKeyConstraint(
            ["user_id", "parent_id"],
            ["profile_facts.user_id", "profile_facts.id"],
            ondelete="CASCADE",
            name="fk_profile_facts_parent",
        ),
    )
    op.create_table(
        "saved_answers",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("key", sa.String(60), nullable=False),
        sa.Column("answer", sa.Text(), nullable=False),
        *owner(),
        sa.UniqueConstraint("user_id", "key"),
    )
    op.create_table(
        "searches",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("settings", sa.JSON(), nullable=False),
        *owner(),
        sa.UniqueConstraint("user_id"),
    )
    for table in ("users", "login_codes", "sessions", "rate_limits"):
        shared(table)
    for table in ("profile_facts", "saved_answers", "searches"):
        owned(table)


def downgrade() -> None:
    for table in (
        "searches",
        "saved_answers",
        "profile_facts",
        "rate_limits",
        "sessions",
        "login_codes",
        "users",
    ):
        op.drop_table(table)
