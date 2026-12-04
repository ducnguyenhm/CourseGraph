"""A course a student describes is theirs: two students adding the same
non-catalog course each get their own title, credits and areas."""

from app.services.own_courses import (
    course_info,
    details_from,
    from_details,
    is_placeholder,
    with_own_courses,
)
from app.services.programs import to_rows
from app.services.requirements import CourseInfo, Engine, Record

CATALOG = {"CSC-121": CourseInfo("CSC", 121, 1.0, frozenset({"SM"}))}
# One student says HIST 999 is a 1-credit AH-or-GL course; another, a
# half-credit Social Science course.
ALICE = details_from("Medieval Cities", 1, ["AH", "GL"], [], [], "W")
BOB = details_from("Oral Histories", 0.5, ["SS"], ["ES"], [])


def test_details_keep_the_old_encoding():
    d = from_details(ALICE)
    assert (d.title, d.credits, d.distribution, d.attributes) == ("Medieval Cities", 1.0, "AH", ["GL"])
    assert d.areas == ["AH", "GL"] and d.own
    # The competence earned in it is one it is offered with.
    assert d.competence_options == ["W"]
    assert from_details(BOB).tags == {"SS", "ES"}


def test_each_student_sees_their_own_description():
    alice = with_own_courses(CATALOG, [("HIST-999", ALICE)])
    bob = with_own_courses(CATALOG, [("HIST-999", BOB)])
    assert alice["HIST-999"] == CourseInfo("HIST", 999, 1.0, frozenset({"AH", "GL"}), stub=True)
    assert bob["HIST-999"] == course_info("HIST-999", BOB)
    assert bob["HIST-999"].credits == 0.5
    # Neither changed the shared catalog.
    assert "HIST-999" not in CATALOG


def _foundations(own):
    catalog = with_own_courses(CATALOG, own)
    tree = to_rows(
        {
            "rule": "all_of",
            "label": "Foundations",
            "children": [
                {"rule": "attribute_count", "n": 1, "attribute": "AH", "exclusive": True, "label": "AH"},
                {"rule": "attribute_count", "n": 1, "attribute": "SS", "exclusive": True, "label": "SS"},
            ],
        }
    )
    record = Record.build([("HIST-999", "completed", None)], catalog)
    return {c.label: c.state for c in Engine(record, catalog).audit("P", tree).root.children}


def test_each_audit_counts_the_students_own_areas():
    assert _foundations([("HIST-999", ALICE)]) == {"AH": "complete", "SS": "outstanding"}
    assert _foundations([("HIST-999", BOB)]) == {"AH": "outstanding", "SS": "complete"}


def test_placeholder_marker():
    assert is_placeholder({"added_by": "student"})
    assert not is_placeholder({}) and not is_placeholder(None)
