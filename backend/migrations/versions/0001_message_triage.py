"""Persist triage output on messages.

Adds ``summary``, ``asks`` and ``deadline`` so the list and detail views can
show triage results without calling an AI provider again.

The upgrade is idempotent: a database created with ``db.create_all()`` already
has the columns, while an older dev database needs them added.

Revision ID: 0001_message_triage
Revises:
Create Date: 2026-12-11
"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = "0001_message_triage"
down_revision = None
branch_labels = None
depends_on = None


def _columns() -> set[str]:
    inspector = sa.inspect(op.get_bind())
    if "messages" not in inspector.get_table_names():
        return set()
    return {column["name"] for column in inspector.get_columns("messages")}


def upgrade():
    existing = _columns()
    if not existing:
        return
    with op.batch_alter_table("messages") as batch_op:
        if "summary" not in existing:
            batch_op.add_column(sa.Column("summary", sa.Text(), nullable=True))
        if "asks" not in existing:
            batch_op.add_column(sa.Column("asks", sa.JSON(), nullable=True))
        if "deadline" not in existing:
            batch_op.add_column(sa.Column("deadline", sa.String(length=64), nullable=True))


def downgrade():
    existing = _columns()
    with op.batch_alter_table("messages") as batch_op:
        if "deadline" in existing:
            batch_op.drop_column("deadline")
        if "asks" in existing:
            batch_op.drop_column("asks")
        if "summary" in existing:
            batch_op.drop_column("summary")
