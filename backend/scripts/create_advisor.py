"""Create a real advisor account, or set a new password for one.

Signup makes student accounts only: an advisor who could create themselves
could ask to advise anyone. On a deployed site the only other advisor is the
public demo one, so real advisors are made here, from a shell on the server
(on Render: the coursegraph-api service -> Shell).

    python -m scripts.create_advisor jsmith "Prof. Jane Smith"
    python -m scripts.create_advisor jsmith --reset-password

The password is asked for twice and never echoed, nor passed as an argument
(where it would sit in the shell history). Piped in, it is read from the
first line of stdin. Advisees are not set here: the advisor asks each
student from /advisees, and the student accepts.
"""

from __future__ import annotations

import argparse
import getpass
import re
import sys

# The same rules as a student login (app/schemas/program.py), so an advisor's
# key can never look like something else.
KEY_PATTERN = re.compile(r"^[a-z0-9][a-z0-9_-]{1,31}$")
MIN_PASSWORD = 8


def problems(key: str, name: str | None, password: str, demo: frozenset[str]) -> list[str]:
    """What is wrong with a new advisor account, empty when it is fine."""
    out = []
    if not KEY_PATTERN.match(key):
        out.append("the login must be 2-32 characters: lowercase letters, digits, - or _")
    if key in demo:
        out.append(f"{key!r} is a demonstration login, whose password is public")
    if name is not None and not name.strip():
        out.append("the name must not be empty")
    if not MIN_PASSWORD <= len(password) <= 128:
        out.append(f"the password must be {MIN_PASSWORD}-128 characters")
    return out


def read_password() -> str:
    if not sys.stdin.isatty():
        return sys.stdin.readline().rstrip("\n")
    first = getpass.getpass("Password: ")
    if getpass.getpass("Again: ") != first:
        raise SystemExit("The passwords differ; nothing was changed.")
    return first


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Create an advisor account, or reset its password.")
    ap.add_argument("key", help="the advisor's login, e.g. jsmith")
    ap.add_argument("name", nargs="?", help='the name students see, e.g. "Prof. Jane Smith"')
    ap.add_argument("--reset-password", action="store_true", help="set a new password for an existing advisor")
    args = ap.parse_args(argv)
    if not args.reset_password and args.name is None:
        ap.error("a new advisor needs a name")

    # Imported here so the checks above work without a database driver.
    from sqlalchemy import select

    from app.db import SessionLocal
    from app.models.account import Account
    from app.models.student import Student
    from app.services.auth import hash_password
    from app.services.demo import demo_keys

    password = read_password()
    errors = problems(args.key, None if args.reset_password else args.name, password, demo_keys())
    if errors:
        print("Not changed: " + "; ".join(errors), file=sys.stderr)
        return 1

    with SessionLocal() as session:
        account = session.scalar(select(Account).where(Account.key == args.key))
        if args.reset_password:
            if account is None or account.role != "advisor":
                print(f"Not changed: no advisor {args.key!r}", file=sys.stderr)
                return 1
            account.password_hash = hash_password(password)
            session.commit()
            print(f"New password set for {account.name} ({account.key}).")
            return 0
        # A login is also a record key, so it must be free as both.
        if account is not None or session.scalar(select(Student.id).where(Student.student_key == args.key)):
            print(f"Not created: the login {args.key!r} is taken", file=sys.stderr)
            return 1
        session.add(Account(key=args.key, role="advisor", name=args.name.strip(), password_hash=hash_password(password)))
        session.commit()
    print(f"Created advisor {args.name.strip()} ({args.key}). They can log in at /login and ask students from /advisees.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
