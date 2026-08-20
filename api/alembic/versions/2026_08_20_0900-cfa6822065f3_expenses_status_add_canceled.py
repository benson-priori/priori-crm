"""Allow 'canceled' expense status

Revision ID: cfa6822065f3
Revises: f3a4b5c6d7e8
Create Date: 2026-08-20 09:00:00.000000

ExpenseStatus.CANCELED, ExpenseService.cancel() and the soft-delete path
behind DELETE /expenses/{id} all exist and the ORM model's __table_args__
already lists 'canceled', but no migration ever widened the CHECK the
expenses table was created with ('pending', 'paid', 'overdue'). Every
cancel therefore fails at flush with a CheckViolation on any database
built from migrations.

Clean upgrade/downgrade on PostgreSQL 16.
"""

from typing import Sequence, Union

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "cfa6822065f3"
down_revision: Union[str, None] = "f3a4b5c6d7e8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# The name the creating migration (eb7d085d46e2) gave this constraint. It is
# wrapped in op.f() at each call site: without that the metadata naming
# convention ("ck_%(table_name)s_%(constraint_name)s") prefixes it a second
# time and the DROP targets a constraint that was never created.
_CONSTRAINT = "ck_expenses_ck_expenses_valid_status"
_TABLE = "expenses"

_NEW_STATUSES = "'pending', 'paid', 'overdue', 'canceled'"
_OLD_STATUSES = "'pending', 'paid', 'overdue'"


def _replace_check(statuses: str) -> None:
    # Drop-and-recreate: PostgreSQL has no ALTER CONSTRAINT for a CHECK body.
    op.drop_constraint(op.f(_CONSTRAINT), _TABLE, type_="check")
    op.create_check_constraint(
        op.f(_CONSTRAINT),
        _TABLE,
        f"status IN ({statuses})",
    )


def upgrade() -> None:
    _replace_check(_NEW_STATUSES)


def downgrade() -> None:
    # Safe only while no expense sits in 'canceled'; the reverse is provided
    # for completeness, not because the lifecycle change is expected to roll
    # back.
    _replace_check(_OLD_STATUSES)
