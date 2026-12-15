"""Add direction column to messages (received | sent).
"""
from alembic import op
import sqlalchemy as sa


revision = "0007_message_direction"
down_revision = "0006_message_body_text"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("messages") as batch_op:
        batch_op.add_column(sa.Column("direction", sa.String(length=10), nullable=False, server_default="received"))


def downgrade() -> None:
    with op.batch_alter_table("messages") as batch_op:
        batch_op.drop_column("direction")
