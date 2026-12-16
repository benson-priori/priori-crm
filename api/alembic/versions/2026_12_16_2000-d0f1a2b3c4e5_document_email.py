"""Email any document, once, and say when it could not be delivered

Revision ID: d0f1a2b3c4e5
Revises: c9e0f1a2b3d4
Create Date: 2026-12-16 20:00:00.000000

Adds to ``email_outbox``: who sent the document, the period of an attached
statement, and a claim so one email is never sent by two processes. The index
finds the last email of a document, which its list and page show.

Every column is empty on existing rows, and no row changes.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "d0f1a2b3c4e5"
down_revision: str | None = "c9e0f1a2b3d4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

DOCUMENT_TYPE_COMMENT = (
    "What the email is about (an EmailedDocument), or 'notification'"
)
OLD_DOCUMENT_TYPE_COMMENT = (
    "Source document noun ('invoice', 'quote', 'purchase_order') for PDF rendering"
)


def _comment(text: str, existing: str) -> None:
    op.alter_column(
        "email_outbox",
        "document_type",
        existing_type=sa.String(20),
        existing_nullable=True,
        comment=text,
        existing_comment=existing,
    )


def upgrade() -> None:
    op.add_column(
        "email_outbox",
        sa.Column(
            "statement_start",
            sa.Date(),
            nullable=True,
            comment="First day of an attached statement",
        ),
    )
    op.add_column(
        "email_outbox",
        sa.Column(
            "statement_end",
            sa.Date(),
            nullable=True,
            comment="Last day of an attached statement",
        ),
    )
    op.add_column(
        "email_outbox",
        sa.Column(
            "sent_by_id",
            postgresql.UUID(as_uuid=True),
            nullable=True,
            comment="Who sent the document, told if it cannot be delivered",
        ),
    )
    op.add_column(
        "email_outbox",
        sa.Column(
            "claimed_until",
            sa.DateTime(timezone=True),
            nullable=True,
            comment="Set while an attempt is under way",
        ),
    )
    op.create_foreign_key(
        "email_outbox_sent_by_id_fkey",
        "email_outbox",
        "users",
        ["sent_by_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(
        "ix_email_outbox_document",
        "email_outbox",
        ["document_type", "document_id", "created_at"],
    )
    _comment(DOCUMENT_TYPE_COMMENT, OLD_DOCUMENT_TYPE_COMMENT)


def downgrade() -> None:
    _comment(OLD_DOCUMENT_TYPE_COMMENT, DOCUMENT_TYPE_COMMENT)
    op.drop_index("ix_email_outbox_document", table_name="email_outbox")
    op.drop_constraint(
        "email_outbox_sent_by_id_fkey", "email_outbox", type_="foreignkey"
    )
    for column in ("claimed_until", "sent_by_id", "statement_end", "statement_start"):
        op.drop_column("email_outbox", column)
