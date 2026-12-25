"""applications"""

import sqlalchemy as sa
from alembic import op

from migrations.security import owned

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "applications",
        sa.Column("id", sa.Integer(), sa.Identity(), nullable=False),
        sa.Column("job_id", sa.Integer(), nullable=False),
        sa.Column("draft", sa.JSON(), nullable=False),
        sa.Column("by_ai", sa.Boolean(), nullable=False),
        sa.Column("approved_words", sa.JSON(), nullable=False),
        sa.Column("questions", sa.JSON(), nullable=False),
        sa.Column("form_read", sa.Boolean(), nullable=False),
        sa.Column("problem", sa.String(length=20), nullable=False),
        sa.Column("stage", sa.String(length=10), nullable=False),
        sa.Column("opened_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("applied_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("remind_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("visa_asked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("visa_answer", sa.String(length=10), nullable=False),
        sa.Column("visa_remind_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(["job_id"], ["jobs.id"], name=op.f("fk_applications_job_id")),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_applications_user_id"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_applications")),
        sa.UniqueConstraint("user_id", "job_id", name=op.f("uq_applications_user_id")),
    )
    op.create_index(op.f("ix_applications_job_id"), "applications", ["job_id"], unique=False)
    op.create_index(op.f("ix_applications_user_id"), "applications", ["user_id"], unique=False)
    op.add_column("saved_answers", sa.Column("question", sa.Text(), nullable=False, server_default=""))
    op.alter_column("saved_answers", "question", server_default=None)
    op.execute("DELETE FROM tasks")  # work that waits only for seconds
    op.add_column("tasks", sa.Column("kind", sa.String(length=20), nullable=False))
    op.add_column("tasks", sa.Column("alive_at", sa.DateTime(timezone=True), nullable=True))
    op.drop_constraint(op.f("uq_tasks_user_id"), "tasks", type_="unique")
    op.create_unique_constraint(
        op.f("uq_tasks_user_id"), "tasks", ["user_id", "job_id", "kind"], postgresql_nulls_not_distinct=True
    )
    op.drop_column("tasks", "started_at")
    owned("applications")


def downgrade() -> None:
    op.execute("DELETE FROM tasks")
    op.add_column("tasks", sa.Column("started_at", sa.DateTime(timezone=True), nullable=True))
    op.drop_constraint(op.f("uq_tasks_user_id"), "tasks", type_="unique")
    op.create_unique_constraint(
        op.f("uq_tasks_user_id"), "tasks", ["user_id", "job_id"], postgresql_nulls_not_distinct=True
    )
    op.drop_column("tasks", "alive_at")
    op.drop_column("tasks", "kind")
    op.drop_column("saved_answers", "question")
    op.drop_index(op.f("ix_applications_user_id"), table_name="applications")
    op.drop_index(op.f("ix_applications_job_id"), table_name="applications")
    op.drop_table("applications")
