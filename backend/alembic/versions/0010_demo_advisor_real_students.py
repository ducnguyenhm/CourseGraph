"""demo advisor: take real students away from the public demo advisor

Revision ID: 0010
Revises: 0009

The demo logins' passwords are printed on /login, so a real student assigned
to (or asked by) the demo advisor has a record anyone can read. From now on
the API refuses such pairs (`Policy`, signup); this removes any made before.
The keys are written out rather than read from data/demo_accounts.json, so
the migration means the same thing however that file changes later.
"""
from collections.abc import Sequence

from alembic import op

revision: str = "0010"
down_revision: str | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

DEMO_ADVISORS = ("advisor",)
DEMO_STUDENTS = ("demo", "demo-2")


def upgrade() -> None:
    for table in ("advisor_assignment", "advisor_invite"):
        op.execute(
            f"""
            DELETE FROM {table} t
            USING account a, student s
            WHERE t.advisor_id = a.id AND t.student_id = s.id
              AND a.key IN ({", ".join(f"'{k}'" for k in DEMO_ADVISORS)})
              AND s.student_key NOT IN ({", ".join(f"'{k}'" for k in DEMO_STUDENTS)})
            """
        )


def downgrade() -> None:
    # The removed pairs exposed real records; they are not put back.
    pass
