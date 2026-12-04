"""Courses a student describes themselves, kept to that student.

Most subjects outside CSC, MATH and ECON are not in the curated catalog, so a
student adding one from their transcript describes it: title, credits, the
Foundations areas it carries. That description belongs on their enrollment.
Until December 2026 it was written into the shared `course_version` row, so
the first student to type "HIST 999, 2 credits, AH" decided what HIST 999
was for every student after them, and their title showed on others' records.

The shared row still exists, as a neutral placeholder (`PLACEHOLDER`), so the
course has an id to hang enrollments on; it says nothing anyone typed. Every
reader that shows or counts a student's own course goes through `described`,
which prefers the enrollment's `details`.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from app.services.requirements import FOUNDATION_AREAS, CourseInfo

# `course_version.extra` on a placeholder made for student-described courses.
PLACEHOLDER = {"added_by": "student"}


def is_placeholder(extra: dict | None) -> bool:
    return (extra or {}).get("added_by") == "student"


def placeholder_title(course_id: str) -> str:
    return course_id.replace("-", " ")


@dataclass(frozen=True)
class Described:
    """What the record shows and counts for one course: the student's own
    description if they gave one, else the catalog's."""

    title: str
    credits: float | None
    distribution: str | None
    attributes: list[str]
    competence_variants: list[str]
    # Entered by the student rather than taken from the catalog.
    own: bool = False

    @property
    def tags(self) -> frozenset[str]:
        return frozenset(self.attributes) | ({self.distribution} if self.distribution else frozenset())

    @property
    def areas(self) -> list[str]:
        return sorted(self.tags & FOUNDATION_AREAS)

    @property
    def competence_options(self) -> list[str]:
        return sorted({*self.competence_variants, *self.attributes} & {"W", "Q", "S"})


def details_from(
    title: str,
    credits: float,
    areas: Iterable[str],
    attributes: Iterable[str],
    competence_variants: Iterable[str],
    competence: str | None = None,
) -> dict:
    """The `enrollment.details` JSON for a course the student described. The
    competence they earned in it is one it is offered with, by definition."""
    return {
        "title": title,
        "credits": float(credits),
        "areas": list(dict.fromkeys(areas)),
        "attributes": list(dict.fromkeys(attributes)),
        "competence_variants": sorted(set(competence_variants) | ({competence} if competence else set())),
    }


def from_details(details: dict) -> Described:
    # First area as the distribution, any "-or-" alternative as an attribute:
    # the encoding the curated fixtures use.
    areas = list(details.get("areas", []))
    return Described(
        title=details["title"],
        credits=float(details["credits"]),
        distribution=areas[0] if areas else None,
        attributes=areas[1:] + list(details.get("attributes", [])),
        competence_variants=list(details.get("competence_variants", [])),
        own=True,
    )


def course_info(course_id: str, details: dict) -> CourseInfo:
    subject, number = course_id.split("-")
    d = from_details(details)
    return CourseInfo(subject, int(number), d.credits if d.credits is not None else 1.0, d.tags, stub=True)


def with_own_courses(catalog: dict[str, CourseInfo], own: Iterable[tuple[str, dict]]) -> dict[str, CourseInfo]:
    """The catalog as one student's engine should see it: their described
    courses added, as they described them. Nobody else's are in it."""
    out = dict(catalog)
    for course_id, details in own:
        out[course_id] = course_info(course_id, details)
    return out
