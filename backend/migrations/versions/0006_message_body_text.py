"""Store the full plain-text body of each synced message.

Until now only a 1,000-character excerpt was kept, so the reader showed just
the snippet when Gmail sent HTML-only mail, and drafts could not see more than
the first few lines. Idempotent.
"""
from alembic import op
import sqlalchemy as sa


revision = "0006_message_body_text"
down_revision = "0005_label_predicted_lane"
branch_labels = None
depends_on = None


def _table_columns(table: str) -> set[str]:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if table not in inspector.get_table_names():
        return set()
    return {col["name"] for col in inspector.get_columns(table)}


def upgrade() -> None:
    if "messages" not in sa.inspect(op.get_bind()).get_table_names():
        return
    if "body_text" not in _table_columns("messages"):
        with op.batch_alter_table("messages") as batch_op:
            batch_op.add_column(sa.Column("body_text", sa.Text(), nullable=True))


def downgrade() -> None:
    if "body_text" in _table_columns("messages"):
        with op.batch_alter_table("messages") as batch_op:
            batch_op.drop_column("body_text")
