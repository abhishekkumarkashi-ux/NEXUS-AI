"""Keep normalized message history independent of delivery state."""

import sqlalchemy as sa
from alembic import op

revision = "b2c3d4e5f607"
down_revision = "a1b2c3d4e5f6"


def upgrade() -> None:
    op.add_column("chat_archive_items", sa.Column("history_json", sa.JSON(), nullable=True))
    table = sa.table(
        "chat_archive_items",
        sa.column("pending_payload_json", sa.JSON()),
        sa.column("history_json", sa.JSON()),
        sa.column("delivery_status"),
    )
    op.execute(
        table.update()
        .where(table.c.delivery_status != "deleted")
        .values(history_json=table.c.pending_payload_json["messages"])
    )


def downgrade() -> None:
    op.drop_column("chat_archive_items", "history_json")
