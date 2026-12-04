"""The checks `scripts/create_advisor.py` makes before touching the database."""

from scripts.create_advisor import problems

DEMO = frozenset({"advisor", "demo", "demo-2"})


def test_a_good_advisor_passes():
    assert problems("jsmith", "Prof. Jane Smith", "correct horse", DEMO) == []
    # Resetting a password needs no name.
    assert problems("jsmith", None, "correct horse", DEMO) == []


def test_a_demo_login_is_refused():
    assert any("demonstration" in p for p in problems("advisor", "Me", "correct horse", DEMO))


def test_bad_key_name_and_password_are_all_reported():
    found = problems("J Smith!", "  ", "short", DEMO)
    assert len(found) == 3
