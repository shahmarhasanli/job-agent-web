"""stored CV files, and files to delete"""

import sqlalchemy as sa
from alembic import op

from migrations.security import owned, shared

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

TIME = sa.DateTime(timezone=True)

# In the database, so that no way of deleting a row can forget the file: also not the foreign key of a deleted account.
# Runs as the tables' owner, because the app may not see the rows of the person whose account it deletes.
QUEUE = """
CREATE FUNCTION queue_file_deletion() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $$
BEGIN
    INSERT INTO public.file_deletions (name, due_at) VALUES (OLD.name, now()) ON CONFLICT DO NOTHING;
    RETURN NULL;
END
$$
"""


def upgrade() -> None:
    op.create_table(
        "file_deletions",
        sa.Column("name", sa.String(length=40), nullable=False),
        sa.Column("due_at", TIME, nullable=False),
        sa.PrimaryKeyConstraint("name", name=op.f("pk_file_deletions")),
    )
    op.create_index(op.f("ix_file_deletions_due_at"), "file_deletions", ["due_at"], unique=False)
    shared("file_deletions")
    op.create_table(
        "cv_files",
        sa.Column("id", sa.Integer(), sa.Identity(), nullable=False),
        sa.Column("name", sa.String(length=40), nullable=False),
        sa.Column("kind", sa.String(length=10), nullable=False),
        sa.Column("size", sa.Integer(), nullable=False),
        sa.Column("saved_at", TIME, nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_cv_files_user_id"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_cv_files")),
        sa.UniqueConstraint("user_id", name=op.f("uq_cv_files_user_id")),
    )
    op.create_index(op.f("ix_cv_files_user_id"), "cv_files", ["user_id"], unique=False)
    owned("cv_files")
    op.execute(QUEUE)
    op.execute(
        "CREATE TRIGGER queue_file_deletion AFTER DELETE ON cv_files "
        "FOR EACH ROW EXECUTE FUNCTION queue_file_deletion()"
    )


def downgrade() -> None:
    """The stored files stay in R2: empty the bucket by hand."""
    op.drop_table("cv_files")
    op.execute("DROP FUNCTION queue_file_deletion()")
    op.drop_table("file_deletions")
