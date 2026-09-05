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

CONSTRAINT_NAME = "ck_customers_valid_status"
TABLE = "customers"


def upgrade() -> None:
    # 1. Data first: no row may violate the constraint we are about to add.
    op.execute(
        f"UPDATE {TABLE} SET status = 'inactive' WHERE status = 'suspended'"  # noqa: S608 — no user input; TABLE is a module constant
    )

    # 2. Then the constraint. Both deployed databases were created with the
    #    permissive version, so it exists and can be dropped unconditionally.
    op.drop_constraint(CONSTRAINT_NAME, TABLE, type_="check")
    op.create_check_constraint(
        CONSTRAINT_NAME,
        TABLE,
        "status IN ('active', 'inactive', 'deleted')",
    )


def downgrade() -> None:
    # Restores the permissive constraint so 'suspended' is accepted again.
    #
    # It deliberately does NOT restore any row to 'suspended': the upgrade
    # folded those into 'inactive' and kept no record of which ones they were.
    # Reintroducing the value is possible; recovering the original data is not.
    op.drop_constraint(CONSTRAINT_NAME, TABLE, type_="check")
    op.create_check_constraint(
        CONSTRAINT_NAME,
        TABLE,
        "status IN ('active', 'inactive', 'suspended', 'deleted')",
    )
