"""Add optional city to owner profiles, their snapshots, and vendors

Revision ID: 5be14b8ea511
Revises: cfa6822065f3
Create Date: 2026-08-25 21:00:00.000000

Documents print a "City, Country" line, and neither the owner profile nor a
vendor had anywhere to hold the city: vendors carried address and country
only, so a document could print "Kenya" but never "Nairobi, Kenya".

Nullable, because it is optional on both forms. Existing rows keep a NULL
city and their documents print the country alone, exactly as before.

owner_profile_snapshots gets the column too. A snapshot is the immutable
copy taken when a document is issued, so without it an issued document
would silently lose its city the moment it was re-rendered.

Clean upgrade/downgrade on PostgreSQL 16.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "5be14b8ea511"
down_revision: Union[str, None] = "cfa6822065f3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_TABLES = ("owner_profiles", "owner_profile_snapshots", "vendors")


def upgrade() -> None:
    for table in _TABLES:
        op.add_column(table, sa.Column("city", sa.String(length=100), nullable=True))


def downgrade() -> None:
    for table in reversed(_TABLES):
        op.drop_column(table, "city")
