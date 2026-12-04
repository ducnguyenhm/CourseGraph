"""A topological order for a program, grouped into rounds.

Each round holds courses that can be taken together; every course sits in a
later round than everything it needs. The number of rounds is the length of
the longest prerequisite chain — Checkpoint 3's chain-based lower bound on
semesters.

Ordering on required edges alone puts courses too early: CSC-340 needs
"CSC 231 or CSC 235", so neither is individually required, yet one of them must
come first. So each course is placed one round after its prerequisite tree is
done, where `and` waits for its slowest child and `or` takes its fastest branch
— the optimistic choice the proposal specifies — and the branch assumed is
reported, so the order is not presented as more certain than it is.
"""

from __future__ import annotations

import itertools
from collections.abc import Iterable
from dataclasses import dataclass, field

from app.schemas.prereq import (
    AndReq,
    ConsentReq,
    CoreqReq,
    CourseLevelReq,
    CourseReq,
    OrReq,
    PlacementReq,
    PrereqNode,
    StandingReq,
)
from app.services.validation import resolve

UNREACHABLE = 10**6


# Semesters that must pass before a standing is reached. A capstone such as
# MATH-495 has no course prerequisite, only senior standing; without this it
# would sort into round one.
STANDING_ROUNDS = {"first_year": 0, "sophomore": 2, "junior": 4, "senior": 6}
_LEVELS = sorted(STANDING_ROUNDS, key=STANDING_ROUNDS.get)


@dataclass(frozen=True)
class Placement:
    round: int  # 1-based
    needs: frozenset[str]  # every course on the assumed path, transitively
    assumed: tuple[str, ...]  # human-readable notes on the branches chosen
    # The assumed path relies on someone's permission. A plan should not count
    # on consent, so such a path is only taken when there is no other.
    via_consent: bool = False
    # The last round the course may sit in: CSC 197 is first-years only, so a
    # student past their second semester cannot take it at all.
    latest: int = UNREACHABLE


@dataclass
class ProgramOrder:
    rounds: list[list[str]]
    assumed: list[str] = field(default_factory=list)

    @property
    def order(self) -> list[str]:
        return [c for r in self.rounds for c in r]


def _name(cid: str) -> str:
    return cid.replace("-", " ")


class Orderer:
    """Rounds from scratch by default (a program's order for a new student).

    For one student, pass `done`: courses completed or in progress (with
    whatever they count as) sit at round 0 and need nothing, so round 1 is
    the student's next term. `terms_elapsed` is how many fall/spring terms
    the student has finished or is finishing, so a senior-standing wait is
    counted from where they are rather than from their first semester.
    """

    def __init__(
        self,
        trees: dict[str, PrereqNode],
        equivalences: dict[str, str] | None = None,
        done: Iterable[str] = (),
        terms_elapsed: int = 0,
    ):
        self.trees = trees
        self.eq = equivalences or {}
        self.done = frozenset(done)
        self.terms_elapsed = terms_elapsed
        self._memo: dict[str, Placement] = {}
        # Courses being placed, by depth on the stack, and for each frame the
        # shallowest of them it ran into again.
        self._depth: dict[str, int] = {}
        self._low: list[int] = []

    def place(self, course_id: str) -> Placement:
        if course_id in self.done:
            return Placement(0, frozenset(), ())
        if course_id in self._memo:
            return self._memo[course_id]
        if course_id in self._depth:
            # Only reachable through an `or` loop; that branch is never the
            # fastest, so make it lose.
            self._low[-1] = min(self._low[-1], self._depth[course_id])
            return Placement(UNREACHABLE, frozenset(), ())
        depth = len(self._low)
        self._depth[course_id] = depth
        self._low.append(UNREACHABLE)
        tree = self.trees.get(course_id)
        options = self._options(tree, course_id) if tree else [Placement(0, frozenset(), ())]
        low = self._low.pop()
        del self._depth[course_id]
        if self._low:
            self._low[-1] = min(self._low[-1], low)
        # The first way in, in preference order, whose standing limit still
        # holds at the course's own round.
        done = next((o for o in options if _in_time(o)), None)
        if done is None:
            placement = Placement(UNREACHABLE, frozenset(), options[0].assumed)
        else:
            placement = Placement(done.round + 1, done.needs, done.assumed, done.via_consent)
        # CSC-200 is "CSC 300 or CSC 150" and CSC-300 needs CSC-200. Placing
        # CSC-200 meets CSC-300 mid-loop, with CSC-200 still a guess, so
        # CSC-300 comes out unreachable. That answer is right for CSC-200 (it
        # cannot come after itself) but not for CSC-300, which is placed
        # again once CSC-200 is settled. Only a course whose loops all close
        # at or below it is kept.
        if low >= depth:
            self._memo[course_id] = placement
        return placement

    def _options(self, node: PrereqNode, owner: str) -> list[Placement]:
        """The ways the tree can be satisfied, best first: for each, when
        (round = the last round it waits for), which courses that uses, and
        what was assumed along the way.

        Usually only the best is kept. Under a standing limit the others are
        kept too, because an `and` sibling can delay the course past the limit
        of the branch an `or` liked best: "CSC 102, and first-year standing or
        CSC 150" for a second-semester student must fall back to CSC 150,
        since CSC 102 already puts the course in their sophomore year."""
        if isinstance(node, AndReq):
            combos = [
                Placement(
                    max(p.round for p in parts),
                    frozenset().union(*(p.needs for p in parts)),
                    tuple(a for p in parts for a in p.assumed),
                    any(p.via_consent for p in parts),
                    min(p.latest for p in parts),
                )
                for parts in itertools.product(*(self._options(c, owner) for c in node.children))
            ]
            # Ranked like an `or`'s branches, so when the best combination
            # misses a deadline the fallback is one without permission if
            # there is one: a plain cross-product order could reach "consent"
            # in one child before a second permission-free branch in another.
            combos.sort(key=_preference)
            return _trim(combos)
        if isinstance(node, OrReq):
            # A branch whose own standing limit has passed by the time it is
            # met cannot be used.
            branches = [
                [o for o in self._options(c, owner) if _in_time(o)] or [Placement(UNREACHABLE, frozenset(), ())]
                for c in node.children
            ]
            flat = [o for b in branches for o in b]
            shared = _shared(flat)
            out = []
            for o in flat:
                assumed = o.assumed
                if len(branches) > 1 and o.needs:
                    chosen = sorted(map(_name, o.needs - shared))
                    if chosen:
                        assumed += (f"{_name(owner)}: assumes {', '.join(chosen)}",)
                out.append(Placement(o.round, o.needs, assumed, o.via_consent, o.latest))
            # A branch that can be met at all, then one that does not depend
            # on permission, then the fastest; ties go to the branch needing
            # the fewest courses, then the first written. "CSC 231 or consent"
            # takes consent when CSC 231 can never come first.
            out.sort(key=_preference)
            return _trim(out)
        return [self._finish(node, owner)]

    def _finish(self, node: PrereqNode, owner: str) -> Placement:
        """A leaf of the tree: its one way to be satisfied."""
        if isinstance(node, (CourseReq, CoreqReq)):
            cid = resolve(node.course_id, self.eq)
            p = self.place(cid)
            # A coreq may share the course's term, so it delays nothing itself
            # (and one already done, at round 0, does not pull it earlier).
            r = max(0, p.round - 1) if isinstance(node, CoreqReq) else p.round
            # A course already done is not something this path still needs,
            # so it does not make the branch through it look longer.
            needs = p.needs if cid in self.done else p.needs | {cid}
            return Placement(r, needs, p.assumed, p.via_consent)
        if isinstance(node, (ConsentReq, PlacementReq)):
            return Placement(0, frozenset(), (), via_consent=True)
        if isinstance(node, StandingReq):
            latest = UNREACHABLE
            if node.max_level and node.max_level != _LEVELS[-1]:
                # Round r comes after terms_elapsed + r - 1 semesters; from
                # STANDING_ROUNDS of the next level on, the student is past
                # max_level. Checked in `place` against the course's own
                # round, once its prerequisites have pushed it back.
                above = _LEVELS[_LEVELS.index(node.max_level) + 1]
                latest = STANDING_ROUNDS[above] - self.terms_elapsed
            wait = STANDING_ROUNDS[node.min_level] - self.terms_elapsed if node.min_level else 0
            if wait > 0:
                note = (
                    f"{_name(owner)}: {node.min_level} standing, so not before semester {wait + 1}"
                    if not self.terms_elapsed
                    else f"{_name(owner)}: {node.min_level} standing, so not before term {wait + 1} from now"
                )
                return Placement(wait, frozenset(), (note,), latest=latest)
            return Placement(0, frozenset(), (), latest=latest)
        if isinstance(node, CourseLevelReq):
            # Optimistic: the earliest qualifying courses, taken in parallel —
            # skipping ones open only by permission (CSC-396 Topics, CSC-398
            # Independent Study), which would "satisfy" CSC-498 in round one.
            candidates = sorted(
                (self.place(cid).via_consent, self.place(cid).round, cid)
                for cid in self.trees
                if cid != owner
                and cid.split("-")[0] == node.subject
                and int(cid.split("-")[1]) >= node.min_number
            )[: node.count]
            if len(candidates) < node.count:
                return Placement(UNREACHABLE, frozenset(), ())
            picked = [cid for _, _, cid in candidates]
            needs = frozenset(picked).union(*(self.place(c).needs for c in picked))
            note = (
                f"{_name(owner)}: assumes {', '.join(map(_name, picked))} for "
                f"'{node.count} {node.subject} course(s) numbered {node.min_number}+'"
            )
            return Placement(
                max(r for _, r, _ in candidates),
                needs,
                (note,),
                any(v for v, _, _ in candidates),
            )
        # none, program: no course to wait for.
        return Placement(0, frozenset(), ())

    def program_order(self, course_ids: set[str]) -> ProgramOrder:
        """Rounds for `course_ids` plus every course on their assumed paths."""
        needed = set(course_ids)
        assumed: list[str] = []
        for cid in sorted(course_ids):
            p = self.place(cid)
            needed |= p.needs
            assumed.extend(a for a in p.assumed if a not in assumed)
        by_round: dict[int, list[str]] = {}
        for cid in needed:
            by_round.setdefault(self.place(cid).round, []).append(cid)
        # Empty rounds are kept, so round n always means "the nth term": a
        # senior-standing capstone sits in round 7 even if 5 and 6 are empty.
        last = max((r for r in by_round if r < UNREACHABLE), default=0)
        rounds = [sorted(by_round.get(r, [])) for r in range(1, last + 1)]
        return ProgramOrder(rounds=rounds, assumed=assumed)


def _preference(p: Placement) -> tuple:
    """Reachable first, then without permission, then fastest, then fewest
    courses; Python's sort keeps the written order for ties."""
    return (p.round >= UNREACHABLE, p.via_consent, p.round, len(p.needs))


def _in_time(p: Placement) -> bool:
    """The course can sit one round after `p` without passing its standing
    limit. Without a limit, an unreachable path still counts as the answer."""
    return p.latest >= UNREACHABLE or p.round + 1 <= p.latest


def _trim(options: list[Placement]) -> list[Placement]:
    """Without a standing limit in play the best way in is the only one that
    can matter, so the alternatives are dropped and nothing multiplies."""
    if all(o.latest >= UNREACHABLE for o in options):
        return options[:1]
    return options


def _shared(parts: list[Placement]) -> frozenset[str]:
    """Courses every branch of an `or` needs anyway — not part of the choice."""
    sets = [p.needs for p in parts]
    return frozenset.intersection(*sets) if sets else frozenset()
