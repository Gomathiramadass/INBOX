"""Add v2 triage/draft fields and knowledge profile.

Adds Gmail signal columns to messages (list_unsubscribe, precedence_bulk,
auto_submitted, noreply_sender, has_calendar_invite, user_in_to,
thread_message_count, user_replied_before, user_sent_last), AI output
persistence columns (key_facts, needs_reply, sender_type, reason, source,
clean_body), and knowledge-profile + placeholder fields to settings/drafts.

The upgrade is idempotent.
"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = "0003_triage_draft_v2"
down_revision = "0002_google_oauth"
branch_labels = None
depends_on = None


def _table_columns(table: str) -> set[str]:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if table not in inspector.get_table_names():
        return set()
    return {column["name"] for column in inspector.get_columns(table)}


def _add_column(table: str, column: sa.Column) -> None:
    if column.name not in _table_columns(table):
        with op.batch_alter_table(table) as batch_op:
            batch_op.add_column(column)


def upgrade() -> None:
    # ---------- messages: v2 triage signal + AI output columns ----------
    _add_column(
        "messages",
        sa.Column("list_unsubscribe", sa.Boolean(), nullable=False, server_default=sa.text("0")),
    )
    _add_column(
        "messages",
        sa.Column("precedence_bulk", sa.Boolean(), nullable=False, server_default=sa.text("0")),
    )
    _add_column(
        "messages",
        sa.Column("auto_submitted", sa.Boolean(), nullable=False, server_default=sa.text("0")),
    )
    _add_column(
        "messages",
        sa.Column("noreply_sender", sa.Boolean(), nullable=False, server_default=sa.text("0")),
    )
    _add_column(
        "messages",
        sa.Column("has_calendar_invite", sa.Boolean(), nullable=False, server_default=sa.text("0")),
    )
    _add_column(
        "messages",
        sa.Column("user_in_to", sa.Boolean(), nullable=False, server_default=sa.text("1")),
    )
    _add_column(
        "messages",
        sa.Column("thread_message_count", sa.Integer(), nullable=True),
    )
    _add_column(
        "messages",
        sa.Column("user_replied_before", sa.Boolean(), nullable=False, server_default=sa.text("0")),
    )
    _add_column(
        "messages",
        sa.Column("user_sent_last", sa.Boolean(), nullable=False, server_default=sa.text("0")),
    )
    _add_column(
        "messages",
        sa.Column("key_facts", sa.Text(), nullable=True),
    )
    _add_column(
        "messages",
        sa.Column("needs_reply", sa.Boolean(), nullable=False, server_default=sa.text("0")),
    )
    _add_column(
        "messages",
        sa.Column("sender_type", sa.String(20), nullable=True),
    )
    _add_column(
        "messages",
        sa.Column("reason", sa.String(120), nullable=True),
    )
    _add_column(
        "messages",
        sa.Column("source", sa.String(10), nullable=True),  # "rule" | "ai"
    )
    _add_column(
        "messages",
        sa.Column("clean_body", sa.Text(), nullable=True),
    )

    # ---------- drafts: placeholders, warnings, assumptions ----------
    _add_column(
        "drafts",
        sa.Column("placeholders", sa.Text(), nullable=True),
    )
    _add_column(
        "drafts",
        sa.Column("warnings", sa.Text(), nullable=True),
    )
    _add_column(
        "drafts",
        sa.Column("assumptions", sa.Text(), nullable=True),
    )

    # ---------- settings: knowledge profile ----------
    _add_column(
        "settings",
        sa.Column("knowledge_profile", sa.Text(), nullable=True),
    )


def downgrade() -> None:
    for table, cols in (
        ("messages", [
            "list_unsubscribe", "precedence_bulk", "auto_submitted", "noreply_sender",
            "has_calendar_invite", "user_in_to", "thread_message_count", "user_replied_before",
            "user_sent_last", "key_facts", "needs_reply", "sender_type", "reason",
            "source", "clean_body",
        ]),
        ("drafts", ["placeholders", "warnings", "assumptions"]),
        ("settings", ["knowledge_profile"]),
    ):
        cols_present = _table_columns(table)
        with op.batch_alter_table(table) as batch_op:
            for col in cols:
                if col in cols_present:
                    batch_op.drop_column(col)
