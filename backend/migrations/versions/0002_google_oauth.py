"""Add multi-account Google OAuth support.

Adds ``account_id`` to messages/drafts/tasks/reminders/slot_proposals so every
owned row belongs to an account, adds OAuth token storage and sync fields to
``accounts``, adds ``active_account_id`` to ``settings``, and adds
``provider_message_id``/``body_excerpt`` to ``messages`` for sync dedup.

The upgrade is idempotent and backfills existing demo rows to the user's demo
account so the single-account (demo) case keeps working unchanged.
"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = "0002_google_oauth"
down_revision = "0001_message_triage"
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
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    # ---------- accounts: OAuth token + sync fields ----------
    if "accounts" in inspector.get_table_names():
        _add_column("accounts", sa.Column("last_sync", sa.DateTime(timezone=True), nullable=True))
        _add_column("accounts", sa.Column("token_expiry", sa.DateTime(timezone=True), nullable=True))
        _add_column("accounts", sa.Column("auto_sync", sa.Boolean(), nullable=False, server_default=sa.text("0")))
        # status already exists; make sure the default reflects connected state
        # (no-op if the column already has data).

    # ---------- settings: active account ----------
    if "settings" in inspector.get_table_names():
        _add_column(
            "settings",
            sa.Column("active_account_id", sa.String(36), nullable=True),
        )

    # ---------- account_id on owned tables ----------
    for table in ("messages", "drafts", "tasks", "reminders", "slot_proposals"):
        if table in inspector.get_table_names():
            _add_column(
                table,
                sa.Column("account_id", sa.String(36), nullable=True),
            )

    # ---------- provider_message_id + body_excerpt on messages ----------
    if "messages" in inspector.get_table_names():
        _add_column(
            "messages",
            sa.Column("provider_message_id", sa.String(255), nullable=True),
        )
        _add_column(
            "messages",
            sa.Column("body_excerpt", sa.String(2000), nullable=True),
        )

    # ---------- indexes (idempotent via create_index if not exists) ----------
    if "messages" in inspector.get_table_names():
        existing_indexes = {ix["name"] for ix in inspector.get_indexes("messages")}
        if "ix_messages_provider_message_id" not in existing_indexes:
            op.create_index(
                "ix_messages_provider_message_id", "messages", ["provider_message_id"]
            )
        if "ix_messages_account_id" not in existing_indexes:
            op.create_index("ix_messages_account_id", "messages", ["account_id"])

    # ---------- backfill: demo data belongs to the user's demo account ----------
    # For each user, find their demo (provider="demo") account and point all
    # their owned rows at it, then mark it active.
    users = sa.text("SELECT id FROM users")
    demo_accounts = sa.text(
        "SELECT id, user_id FROM accounts WHERE provider='demo'"
    )
    conn = op.get_bind()
    user_rows = conn.execute(sa.text("SELECT id FROM users")).fetchall()
    for (user_id,) in user_rows:
        acct = conn.execute(
            sa.text(
                "SELECT id FROM accounts WHERE user_id=:uid AND provider='demo' "
                "ORDER BY created_at LIMIT 1"
            ),
            {"uid": user_id},
        ).fetchone()
        if not acct:
            continue
        account_id = acct[0]
        # Tables with a direct user_id column.
        for table in ("messages", "drafts", "tasks"):
            if table in inspector.get_table_names():
                conn.execute(
                    sa.text(
                        f"UPDATE {table} SET account_id=:aid "
                        f"WHERE user_id=:uid AND account_id IS NULL"
                    ),
                    {"aid": account_id, "uid": user_id},
                )
        # reminders and slot_proposals reference messages, not users directly.
        for table in ("reminders", "slot_proposals"):
            if table in inspector.get_table_names():
                conn.execute(
                    sa.text(
                        f"UPDATE {table} SET account_id=:aid "
                        f"WHERE message_id IN (SELECT id FROM messages WHERE user_id=:uid) "
                        f"AND account_id IS NULL"
                    ),
                    {"aid": account_id, "uid": user_id},
                )
        conn.execute(
            sa.text(
                "UPDATE settings SET active_account_id=:aid WHERE user_id=:uid AND active_account_id IS NULL"
            ),
            {"aid": account_id, "uid": user_id},
        )
    conn.commit()


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    # Remove backfilled account ownership (best effort).
    with op.batch_alter_table("settings") as batch_op:
        if "active_account_id" in _table_columns("settings"):
            batch_op.drop_column("active_account_id")

    for table in ("messages", "drafts", "tasks", "reminders", "slot_proposals"):
        if table in inspector.get_table_names():
            cols = _table_columns(table)
            with op.batch_alter_table(table) as batch_op:
                if "account_id" in cols:
                    batch_op.drop_column("account_id")

    if "messages" in inspector.get_table_names():
        cols = _table_columns("messages")
        with op.batch_alter_table("messages") as batch_op:
            if "provider_message_id" in cols:
                batch_op.drop_column("provider_message_id")
            if "body_excerpt" in cols:
                batch_op.drop_column("body_excerpt")

    if "accounts" in inspector.get_table_names():
        cols = _table_columns("accounts")
        with op.batch_alter_table("accounts") as batch_op:
            if "last_sync" in cols:
                batch_op.drop_column("last_sync")
            if "token_expiry" in cols:
                batch_op.drop_column("token_expiry")
            if "auto_sync" in cols:
                batch_op.drop_column("auto_sync")
