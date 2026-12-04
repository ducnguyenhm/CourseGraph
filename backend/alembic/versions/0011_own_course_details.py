"""own course details: a student's description of a course stays on their enrollment

Revision ID: 0011
Revises: 0010

A course a student added from their transcript (not in the catalog) used to
be described in the shared course_version row, so the first student's title,
credits and areas applied to everyone who added that course later. Each
enrollment now carries its own description (`enrollment.details`), and the
shared row becomes a neutral placeholder: the course id as its title, no
credits, no areas. Existing enrollments keep exactly what they showed before.
"""
import json
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0011"
down_revision: str | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Written out, not imported: a migration must mean the same thing later.
AREAS = {"AH", "SM", "SS", "LA", "GL", "PPD"}


def upgrade() -> None:
    op.add_column("enrollment", sa.Column("details", JSONB, nullable=True))
    bind = op.get_bind()
    rows = bind.execute(
        sa.text(
            """
            SELECT e.id AS enrollment_id, v.title, v.credits_min, v.credits_max,
                   v.distribution, v.attributes, v.competence_variants
            FROM enrollment e
            JOIN student s ON s.id = e.student_id
            JOIN course_version v
              ON v.course_id = e.course_id AND v.catalog_year_id = s.catalog_year_id
            WHERE v.extra->>'added_by' = 'student'
            """
        )
    ).mappings()
    for r in rows:
        attributes = list(r["attributes"] or [])
        # The old encoding: first area as the distribution, any "-or-"
        # alternative among the attributes, then FYS/ES.
        areas = ([r["distribution"]] if r["distribution"] else []) + [a for a in attributes if a in AREAS]
        credits = r["credits_max"] if r["credits_max"] is not None else r["credits_min"]
        details = {
            "title": r["title"],
            "credits": float(credits) if credits is not None else 1.0,
            "areas": areas,
            "attributes": [a for a in attributes if a not in AREAS],
            "competence_variants": list(r["competence_variants"] or []),
        }
        bind.execute(
            sa.text("UPDATE enrollment SET details = CAST(:details AS jsonb) WHERE id = :id"),
            {"details": json.dumps(details), "id": r["enrollment_id"]},
        )
    bind.execute(
        sa.text(
            """
            UPDATE course_version v
            SET title = replace(c.course_id, '-', ' '),
                credits_min = NULL, credits_max = NULL, distribution = NULL,
                attributes = '[]'::jsonb, competence_variants = '[]'::jsonb
            FROM course c
            WHERE c.id = v.course_id AND v.extra->>'added_by' = 'student'
            """
        )
    )


def downgrade() -> None:
    # The placeholders stay neutral: putting one student's description back
    # into the shared row is the leak this migration closed.
    op.drop_column("enrollment", "details")
