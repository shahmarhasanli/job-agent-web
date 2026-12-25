"""last visit of an account, and counts for the owner"""

import sqlalchemy as sa
from alembic import op

from migrations.security import ROLE

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

TIME = sa.DateTime(timezone=True)

# Runs as the tables' owner, whom row-level security lets see everyone, so it must never return more than counts.
STEPS = """
CREATE FUNCTION site_steps() RETURNS json LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp
AS $$
    SELECT json_build_object(
        'cv', (SELECT count(DISTINCT user_id) FROM public.profile_facts WHERE status = 'confirmed'),
        'search', (SELECT count(*) FROM public.searches),
        'matches', (SELECT count(DISTINCT user_id) FROM public.user_jobs WHERE score IS NOT NULL),
        'application', (SELECT count(DISTINCT user_id) FROM public.applications),
        'applied', (SELECT count(DISTINCT user_id) FROM public.applications WHERE applied_at IS NOT NULL)
    )
$$
"""


def upgrade() -> None:
    op.add_column("users", sa.Column("seen_at", TIME, nullable=False, server_default=sa.func.now()))
    op.alter_column("users", "seen_at", server_default=None)
    op.add_column("users", sa.Column("warned_at", TIME))
    op.execute(STEPS)
    op.execute("REVOKE ALL ON FUNCTION site_steps() FROM PUBLIC")
    op.execute(f"GRANT EXECUTE ON FUNCTION site_steps() TO {ROLE}")


def downgrade() -> None:
    op.execute("DROP FUNCTION site_steps()")
    op.drop_column("users", "warned_at")
    op.drop_column("users", "seen_at")
