"""Prompt 5: Accuracy and human-voice upgrade.

Adds triage-accuracy layers (sender stats, learned rules, similar-corrections
few-shot, needs_review, verifier promotion) and draft-quality layers (voice
profile, calibration, edit tracking).

New tables:
- sender_stats: per-sender behavior signals + sender_importance
- learned_rule: (sender/domain, subject_pattern) -> lane after 2 corrections
- label: user training labels (message_id, lane, source="train")
- corrected_mail: corrected mails for few-shot similarity
- voice_profile: per-user voice calibration
- draft_edit: (draft_id, final_text, edit_distance) for learning from edits

The upgrade is idempotent.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import ForeignKey
import uuid


# revision identifiers, used by Alembic.
revision = "0004_triage_draft_accuracy"
down_revision = "0003_triage_draft_v2"
branch_labels = None
depends_on = None


def _table_columns(table: str) -> set[str]:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if table not in inspector.get_table_names():
        return set()
    return {column["name"] for column in inspector.get_columns(table)}


def _table_exists(table: str) -> bool:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    return table in inspector.get_table_names()


def _add_column(table: str, column: sa.Column) -> None:
    if column.name not in _table_columns(table):
        with op.batch_alter_table(table) as batch_op:
            batch_op.add_column(column)


def upgrade() -> None:
    # ---------- messages: accuracy fields ----------
    _add_column(
        "messages",
        sa.Column("needs_review", sa.Boolean(), nullable=False, server_default=sa.text("0")),
    )
    _add_column(
        "messages",
        sa.Column("lane_confidence_gap", sa.Float(), nullable=True),
    )
    _add_column(
        "messages",
        sa.Column("rules_disagree", sa.Boolean(), nullable=False, server_default=sa.text("0")),
    )

    # ---------- sender_stats ----------
    if not _table_exists("sender_stats"):
        op.create_table(
            "sender_stats",
            sa.Column("id", sa.String(36), primary_key=True, default=lambda: str(uuid.uuid4())),
            sa.Column("user_id", sa.String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True),
            sa.Column("sender_email", sa.String(320), nullable=False, index=True),
            sa.Column("sender_domain", sa.String(255), nullable=False, index=True),
            sa.Column("messages_received", sa.Integer(), nullable=False, server_default=sa.text("0")),
            sa.Column("times_replied", sa.Integer(), nullable=False, server_default=sa.text("0")),
            sa.Column("avg_reply_time_seconds", sa.Float(), nullable=True),
            sa.Column("times_archived_without_reading", sa.Integer(), nullable=False, server_default=sa.text("0")),
            sa.Column("times_reclassified", sa.Integer(), nullable=False, server_default=sa.text("0")),
            sa.Column("sender_importance", sa.Float(), nullable=False, server_default=sa.text("0")),
            sa.Column("last_updated", sa.DateTime(timezone=True), nullable=True),
            sa.UniqueConstraint("user_id", "sender_email", name="uq_sender_stats_user_email"),
        )

    # ---------- learned_rule ----------
    if not _table_exists("learned_rule"):
        op.create_table(
            "learned_rule",
            sa.Column("id", sa.String(36), primary_key=True, default=lambda: str(uuid.uuid4())),
            sa.Column("user_id", sa.String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True),
            sa.Column("target_type", sa.String(20), nullable=False),  # "sender" | "domain"
            sa.Column("target_value", sa.String(320), nullable=False, index=True),
            sa.Column("subject_pattern", sa.String(500), nullable=True),
            sa.Column("lane", sa.Integer(), nullable=False),
            sa.Column("correction_count", sa.Integer(), nullable=False, server_default=sa.text("0")),
            sa.Column("confirmed", sa.Boolean(), nullable=False, server_default=sa.text("0")),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
            sa.UniqueConstraint("user_id", "target_type", "target_value", "subject_pattern", name="uq_learned_rule"),
        )

    # ---------- label ----------
    if not _table_exists("label"):
        op.create_table(
            "label",
            sa.Column("id", sa.String(36), primary_key=True, default=lambda: str(uuid.uuid4())),
            sa.Column("user_id", sa.String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True),
            sa.Column("message_id", sa.String(36), ForeignKey("messages.id", ondelete="CASCADE"), nullable=False, index=True),
            sa.Column("lane", sa.Integer(), nullable=False),
            sa.Column("source", sa.String(20), nullable=False),  # "train" | "correct"
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
            sa.UniqueConstraint("message_id", name="uq_label_message"),
        )

    # ---------- corrected_mail ----------
    if not _table_exists("corrected_mail"):
        op.create_table(
            "corrected_mail",
            sa.Column("id", sa.String(36), primary_key=True, default=lambda: str(uuid.uuid4())),
            sa.Column("user_id", sa.String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True),
            sa.Column("message_id", sa.String(36), ForeignKey("messages.id", ondelete="CASCADE"), nullable=False, index=True),
            sa.Column("lane", sa.Integer(), nullable=False),
            sa.Column("subject", sa.String(500), nullable=True),
            sa.Column("sender_domain", sa.String(255), nullable=True),
            sa.Column("body_text", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
        )

    # ---------- voice_profile ----------
    if not _table_exists("voice_profile"):
        op.create_table(
            "voice_profile",
            sa.Column("user_id", sa.String(36), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True, index=True),
            sa.Column("greeting", sa.String(200), nullable=True),
            sa.Column("sign_off", sa.String(200), nullable=True),
            sa.Column("average_length", sa.Integer(), nullable=True),
            sa.Column("formality", sa.String(20), nullable=True),  # friendly | neutral | formal
            sa.Column("uses_contractions", sa.Boolean(), nullable=False, server_default=sa.text("0")),
            sa.Column("favourite_phrases", sa.Text(), nullable=True),  # JSON array
            sa.Column("never_write", sa.Text(), nullable=True),  # JSON array
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        )

    # ---------- draft_edit columns on drafts ----------
    _add_column(
        "drafts",
        sa.Column("final_text", sa.Text(), nullable=True),
    )
    _add_column(
        "drafts",
        sa.Column("edit_distance", sa.Integer(), nullable=True),
    )

    # ---------- indexes ----------
    if _table_exists("sender_stats"):
        op.create_index("ix_sender_stats_user_importance", "sender_stats", ["user_id", "sender_importance"])
    if _table_exists("label"):
        op.create_index("ix_label_user_lane", "label", ["user_id", "lane"])
    if _table_exists("corrected_mail"):
        op.create_index("ix_corrected_mail_user", "corrected_mail", ["user_id"])


def downgrade() -> None:
    with op.batch_alter_table("drafts") as batch_op:
        if "final_text" in _table_columns("drafts"):
            batch_op.drop_column("final_text")
        if "edit_distance" in _table_columns("drafts"):
            batch_op.drop_column("edit_distance")

    with op.batch_alter_table("messages") as batch_op:
        if "needs_review" in _table_columns("messages"):
            batch_op.drop_column("needs_review")
        if "lane_confidence_gap" in _table_columns("messages"):
            batch_op.drop_column("lane_confidence_gap")
        if "rules_disagree" in _table_columns("messages"):
            batch_op.drop_column("rules_disagree")

    for table in ("sender_stats", "learned_rule", "label", "corrected_mail", "voice_profile"):
        if _table_exists(table):
            op.drop_table(table)
