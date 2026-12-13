"""Store the model's original guess alongside each training label.

Accuracy can only be measured if we keep what the AI predicted *before* the
user corrected it. Idempotent.
"""
from alembic import op
import sqlalchemy as sa


revision = "0005_label_predicted_lane"
down_revision = "0004_triage_draft_accuracy"
branch_labels = None
depends_on = None


def _table_columns(table: str) -> set[str]:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if table not in inspector.get_table_names():
        return set()
    return {col["name"] for col in inspector.get_columns(table)}


def upgrade() -> None:
    if "label" not in sa.inspect(op.get_bind()).get_table_names():
        return
    if "predicted_lane" not in _table_columns("label"):
        with op.batch_alter_table("label") as batch_op:
            batch_op.add_column(sa.Column("predicted_lane", sa.Integer(), nullable=True))


def downgrade() -> None:
    if "predicted_lane" in _table_columns("label"):
        with op.batch_alter_table("label") as batch_op:
            batch_op.drop_column("predicted_lane")
