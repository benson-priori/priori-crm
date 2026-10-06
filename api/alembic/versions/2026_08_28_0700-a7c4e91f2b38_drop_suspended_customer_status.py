"""Drop the 'suspended' customer status

Revision ID: a7c4e91f2b38
Revises: 5be14b8ea511
Create Date: 2026-08-28 07:00:00.000000

Customer status becomes active / inactive / deleted. 'suspended' was removed
from CustomerStatus, the API schemas and the frontend enum options, but the
model's CheckConstraint is only the ORM's *description* of the table — no
migration ever altered the constraint in a real database. Model and schema had
therefore drifted: the code refused to produce 'suspended' while every
deployed database still permitted and held it.

Order matters, and it is the whole point of this migration:

  1. Normalise existing rows to 'inactive' FIRST.
  2. Only then tighten the constraint.

Reversing those two steps would abort the deploy on any database holding a
suspended customer — which is exactly the case this exists to handle. With
this order the migration is safe on a populated production database.

'inactive' is the chosen target because it is the nearest surviving meaning:
both describe an account that is not currently transacting but has not been
deleted. The mapping is one-way — a downgrade restores the permissive
constraint but cannot tell which 'inactive' rows were once 'suspended', so
that distinction is not recoverable. See the downgrade note below.

Clean upgrade/downgrade on PostgreSQL 16.
"""

from typing import Sequence, Union

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "a7c4e91f2b38"
down_revision: Union[str, None] = "5be14b8ea511"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABLE = "customers"

# The metadata naming convention is "ck_%(table_name)s_%(constraint_name)s",
# so create_check_constraint() takes the BARE suffix and expands it to
# CONSTRAINT_NAME below. Passing the full name there would double the prefix
# ("ck_customers_ck_customers_valid_status"). Raw SQL gets no such expansion,
# so the DROP statements need the expanded name.
CONSTRAINT_SUFFIX = "valid_status"
CONSTRAINT_NAME = f"ck_{TABLE}_{CONSTRAINT_SUFFIX}"


def upgrade() -> None:
    # 1. Data first: no row may violate the constraint we are about to add.
    op.execute(
        f"UPDATE {TABLE} SET status = 'inactive' WHERE status = 'suspended'"  # noqa: S608 — no user input; TABLE is a module constant
    )

    # 2. Then the constraint. It may or may not be there: no migration ever
    #    created it (0001_initial defines status as a plain String), so a
    #    freshly built database has no such constraint, while the deployed
    #    ones were given it out of band. DROP IF EXISTS covers both without
    #    assuming which case we are in.
    op.execute(f"ALTER TABLE {TABLE} DROP CONSTRAINT IF EXISTS {CONSTRAINT_NAME}")
    op.create_check_constraint(
        CONSTRAINT_SUFFIX,
        TABLE,
        "status IN ('active', 'inactive', 'deleted')",
    )


def downgrade() -> None:
    # Restores the permissive constraint so 'suspended' is accepted again.
    #
    # It deliberately does NOT restore any row to 'suspended': the upgrade
    # folded those into 'inactive' and kept no record of which ones they were.
    # Reintroducing the value is possible; recovering the original data is not.
    op.execute(f"ALTER TABLE {TABLE} DROP CONSTRAINT IF EXISTS {CONSTRAINT_NAME}")
    op.create_check_constraint(
        CONSTRAINT_SUFFIX,
        TABLE,
        "status IN ('active', 'inactive', 'suspended', 'deleted')",
    )
