from pathlib import Path

import pytest

from app.schemas.prereq import parse
from app.services.fixtures import check, parse_trees
from app.services.ordering import UNREACHABLE, Orderer

DATA = Path(__file__).resolve().parent.parent / "data"
C = lambda c: {"type": "course", "course_id": c}  # noqa: E731


@pytest.fixture(scope="module")
def catalog() -> Orderer:
    fixtures = check([DATA / f"{s}_catalog_2025_26.json" for s in ("csc", "math", "econ")])
    return Orderer(parse_trees(fixtures), fixtures.renumbering)


def round_of(order, cid):
    return next(i for i, r in enumerate(order.rounds, 1) if cid in r)


def test_every_course_comes_after_everything_it_needs(catalog):
    order = catalog.program_order({"CSC-498", "CSC-340", "MATH-323", "ECON-450"})
    for cid in order.order:
        for need in catalog.place(cid).needs:
            assert round_of(order, need) < round_of(order, cid), (need, cid)


def test_or_is_not_ignored(catalog):
    """CSC-340 needs 231 or 235 — both in round 3 — so it lands in round 4,
    not round 3 as required-edges-only ordering would put it."""
    order = catalog.program_order({"CSC-340"})
    assert order.rounds[:3] == [["CSC-121"], ["CSC-125"], ["CSC-231"]]
    assert round_of(order, "CSC-340") == 4
    assert any("CSC 340: assumes CSC 231" in a for a in order.assumed)


def test_cs_major_core(catalog):
    order = catalog.program_order(
        {"CSC-121", "CSC-125", "CSC-231", "CSC-235", "CSC-236", "CSC-498", "MATH-123"}
    )
    assert order.rounds[0] == ["CSC-121", "MATH-123"]
    assert order.rounds[1] == ["CSC-125"]
    assert {"CSC-231", "CSC-235"} <= set(order.rounds[2])
    # CSC-498 needs senior standing and a 300-level CSC course; both are
    # reported as assumptions rather than hidden, and the empty rounds before
    # it are kept so round 7 still means the seventh term.
    assert order.rounds[-1] == ["CSC-498"]
    assert len(order.rounds) == 7 and order.rounds[4:6] == [[], []]
    assert any("CSC 498: senior standing" in a for a in order.assumed)
    assert any("CSC 498: assumes" in a for a in order.assumed)


def test_consent_is_never_the_assumed_way_in(catalog):
    """MATH-270 is 'MATH 152 or permission': a plan must not count on the
    permission, and CSC-498's 300-level course must not be Topics or
    Independent Study, which are open only by consent."""
    order = catalog.program_order({"MATH-270", "CSC-498"})
    assert round_of(order, "MATH-270") > round_of(order, "MATH-152")
    assert not {"CSC-396", "CSC-398", "CSC-496"} & set(order.order)


def test_retired_reference_orders_by_its_successor(catalog):
    order = catalog.program_order({"MATH-323"})
    assert "CSC-233" not in order.order
    if "CSC-236" in order.order:  # unless MATH-323's other branch was assumed
        assert round_of(order, "MATH-323") > round_of(order, "CSC-236")


def test_coreq_may_share_a_round():
    trees = {
        "MATH-441": parse(None),
        "MATH-442": parse({"type": "coreq", "course_id": "MATH-441"}),
    }
    order = Orderer(trees).program_order({"MATH-442"})
    assert order.rounds == [["MATH-441", "MATH-442"]]


def test_or_loop_terminates_and_takes_the_escape():
    trees = {
        "CSC-121": parse(None),
        "CSC-125": parse({"type": "or", "children": [C("CSC-121"), C("CSC-235")]}),
        "CSC-235": parse(C("CSC-125")),
    }
    order = Orderer(trees).program_order({"CSC-235"})
    assert order.rounds == [["CSC-121"], ["CSC-125"], ["CSC-235"]]


OR = lambda *c: {"type": "or", "children": list(c)}  # noqa: E731
AND = lambda *c: {"type": "and", "children": list(c)}  # noqa: E731


def test_course_met_mid_loop_is_placed_once_the_loop_settles():
    """CSC-200 is "CSC 300 or CSC 150"; CSC-300 needs CSC-200. Placing CSC-200
    first meets CSC-300 while CSC-200 is unsettled; CSC-300 used to stay
    unreachable for good and drop out of the order."""
    trees = {
        "CSC-150": parse(None),
        "CSC-200": parse(OR(C("CSC-300"), C("CSC-150"))),
        "CSC-300": parse(C("CSC-200")),
    }
    order = Orderer(trees).program_order({"CSC-200", "CSC-300"})
    assert order.rounds == [["CSC-150"], ["CSC-200"], ["CSC-300"]]


def test_consent_beats_a_branch_that_can_never_be_met():
    """"CSC 300 or consent", where CSC 300 needs this course: consent is the
    only way in, so the course is reachable, by permission."""
    trees = {
        "CSC-200": parse(OR(C("CSC-300"), {"type": "consent"})),
        "CSC-300": parse(C("CSC-200")),
    }
    p = Orderer(trees).place("CSC-200")
    assert (p.round, p.via_consent) == (1, True)


def test_first_year_only_course_closes_once_the_student_is_past_it():
    """CSC 197 is first-years only: open for a second-semester student's next
    term, gone for a sophomore, and gone for a first-year whose prerequisite
    pushes it into the sophomore year."""
    first_years = {"type": "standing", "max_level": "first_year"}
    trees = {
        "CSC-101": parse(None),
        "CSC-197": parse(first_years),
        "CSC-198": parse(AND(C("CSC-101"), first_years)),
    }
    assert Orderer(trees, terms_elapsed=1).place("CSC-197").round == 1
    assert Orderer(trees, terms_elapsed=2).place("CSC-197").round >= UNREACHABLE
    assert Orderer(trees, terms_elapsed=0).place("CSC-198").round == 2
    assert Orderer(trees, terms_elapsed=1).place("CSC-198").round >= UNREACHABLE


def test_and_sibling_delay_falls_back_to_the_branch_without_a_limit():
    """CSC-200 is "CSC 102, and first-year standing or CSC 150". For a
    second-semester student the standing branch is faster on its own, but
    CSC 102 (after CSC 101) already puts CSC-200 in the sophomore year, so it
    must go through CSC 150 instead of being unreachable."""
    trees = {
        "CSC-101": parse(None),
        "CSC-102": parse(C("CSC-101")),
        "CSC-150": parse(None),
        "CSC-200": parse(AND(C("CSC-102"), OR({"type": "standing", "max_level": "first_year"}, C("CSC-150")))),
        "CSC-201": parse(AND(C("CSC-101"), OR({"type": "standing", "max_level": "first_year"}, C("CSC-150")))),
    }
    p = Orderer(trees, terms_elapsed=1).place("CSC-200")
    assert p.round == 3
    assert p.needs == {"CSC-101", "CSC-102", "CSC-150"}
    # CSC-201 waits only for CSC 101, so a new student takes it in their
    # second semester, still a first-year: the standing branch holds.
    assert Orderer(trees).place("CSC-201").needs == {"CSC-101"}


def test_and_falls_back_to_a_combination_without_consent():
    """CSC-300 is "first-year standing or CSC 150, and CSC 102 or (consent
    while a first-year)". For a second-semester student the fastest pair
    misses the deadline. In plain product order the next pair is the one
    through consent; the one through CSC 150 and CSC 102 needs no one's
    permission, so it is the fallback."""
    first_year = {"type": "standing", "max_level": "first_year"}
    trees = {
        "CSC-101": parse(None),
        "CSC-102": parse(None),
        "CSC-150": parse(C("CSC-101")),
        "CSC-300": parse(AND(OR(first_year, C("CSC-150")), OR(C("CSC-102"), AND({"type": "consent"}, first_year)))),
    }
    p = Orderer(trees, terms_elapsed=1).place("CSC-300")
    assert not p.via_consent
    assert (p.round, p.needs) == (3, {"CSC-101", "CSC-102", "CSC-150"})
