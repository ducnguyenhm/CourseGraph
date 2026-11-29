"""Which courses a program mentions.

The program filter shows a program's courses, and the topological order is
computed over them. Deciding whether a student *satisfies* a requirement is
`requirements.py`; this module only reads and checks the trees.
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from dataclasses import dataclass, field

from app.schemas.prereq import normalize_id

RULE_TYPES = {
    "all_of",
    "any_of",
    "specific_course",
    "n_from_set",
    "credit_minimum",
    "attribute_count",
}
# Keys of a requirement node that are structure, not part of its spec.
STRUCTURAL = {"label", "rule", "children", "notes"}


@dataclass
class RequirementRow:
    label: str
    rule_type: str
    spec: dict
    notes: str = ""
    children: list["RequirementRow"] = field(default_factory=list)


def _check_spec(rule: str, spec: dict, has_children: bool) -> None:
    """Reject a node the engine could not evaluate, at seed time rather than
    at the first audit."""
    def need(*keys: str) -> None:
        missing = [k for k in keys if k not in spec]
        if missing:
            raise ValueError(f"{rule} needs {', '.join(missing)}")

    if rule in ("all_of", "any_of"):
        if not has_children:
            raise ValueError(f"{rule} has no children")
        return
    if has_children:
        raise ValueError(f"{rule} cannot have children")
    def whole_n() -> None:
        # `n` becomes a range() of slots; "2" or 2.5 would only fail there.
        n = spec["n"]
        if isinstance(n, bool) or not isinstance(n, int) or n < 1:
            raise ValueError(f"{rule} n must be a whole number of at least 1, got {n!r}")

    if rule == "specific_course":
        need("course_id")
    elif rule == "n_from_set":
        need("n")
        whole_n()
        if "courses" not in spec and "subject" not in spec:
            raise ValueError("n_from_set needs 'courses' or 'subject'")
    elif rule == "credit_minimum":
        need("credits")
        c = spec["credits"]
        if isinstance(c, bool) or not isinstance(c, (int, float)) or not math.isfinite(c) or c <= 0:
            raise ValueError(f"credit_minimum credits must be a positive number, got {c!r}")
    elif rule == "attribute_count":
        need("n", "attribute")
        whole_n()
        if spec.get("distinct_group") and not spec.get("exclusive"):
            raise ValueError("distinct_group only applies to an exclusive attribute_count")
    if spec.get("scope", "record") not in ("record", "program"):
        raise ValueError(f"unknown scope {spec['scope']!r}")


def to_rows(node: dict) -> RequirementRow:
    """A fixture requirement node -> a row tree, ids normalised."""
    rule = node["rule"]
    if rule not in RULE_TYPES:
        raise ValueError(f"unknown requirement rule {rule!r}")
    spec = {k: v for k, v in node.items() if k not in STRUCTURAL}
    _check_spec(rule, spec, bool(node.get("children")))
    if "course_id" in spec:
        spec["course_id"] = normalize_id(spec["course_id"])
    for key in ("courses", "exclude"):
        if key in spec:
            spec[key] = [normalize_id(c) for c in spec[key]]
    return RequirementRow(
        label=node.get("label", ""),
        rule_type=rule,
        spec=spec,
        notes=node.get("notes", ""),
        children=[to_rows(c) for c in node.get("children", [])],
    )


def referenced_ids(rows: Iterable[tuple[str, dict]]) -> set[str]:
    """Every course id a requirement names explicitly (for validation)."""
    out: set[str] = set()
    for _, spec in rows:
        if "course_id" in spec:
            out.add(spec["course_id"])
        out.update(spec.get("courses", []))
        out.update(spec.get("exclude", []))
    return out


@dataclass
class ProgramCourses:
    fixed: set[str]  # named outright: every student takes these
    chosen: set[str]  # drawn from a set: a student takes some of these


def program_courses(
    rows: Iterable[tuple[str, dict]], catalog: dict[str, tuple[str, int]]
) -> ProgramCourses:
    """rows: (rule_type, spec) for every requirement of one program version.
    catalog: course id -> (subject, number), for filter-style sets."""
    fixed: set[str] = set()
    chosen: set[str] = set()
    for rule_type, spec in rows:
        if rule_type == "specific_course":
            fixed.add(spec["course_id"])
        elif rule_type == "n_from_set":
            chosen.update(spec.get("courses", []))
            if "subject" in spec:
                excluded = set(spec.get("exclude", []))
                chosen.update(
                    cid
                    for cid, (subject, number) in catalog.items()
                    if subject == spec["subject"]
                    and number >= spec.get("min_number", 0)
                    and cid not in excluded
                )
    return ProgramCourses(fixed=fixed, chosen=chosen - fixed)


def walk(row: RequirementRow) -> Iterable[RequirementRow]:
    yield row
    for c in row.children:
        yield from walk(c)
