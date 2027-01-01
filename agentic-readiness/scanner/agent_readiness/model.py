"""Core types and the level rule. No I/O here: everything is pure so it can be unit-tested."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from enum import Enum
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .context import Context


class Status(str, Enum):
    PASS = "pass"  # noqa: S105 - a status name, not a credential
    FAIL = "fail"
    INCONCLUSIVE = "inconclusive"  # tried, could not decide (no access, ambiguous evidence)
    NA = "n/a"  # not applicable to this repository (stated reason)
    NOT_AUTOMATED = "not-automated"  # needs human or LLM judgment: never auto-scored


DECIDED = {Status.PASS, Status.FAIL}


class Tier(str, Enum):
    """How the result is obtained. Borrowed from the 'execution tier' idea: say how much to trust it."""

    A = "A"  # deterministic: file/config/API facts, no interpretation
    B = "B"  # deterministic heuristic: patterns over files, may have false positives/negatives
    C = "C"  # judgment: needs a human or an LLM; recorded as NOT_AUTOMATED unless supplied


LEVEL_NAMES = {1: "Functional", 2: "Documented", 3: "Standardized", 4: "Optimized", 5: "Autonomous"}


@dataclass
class Result:
    status: Status
    evidence: str
    confidence: str = "high"  # high | medium | low


@dataclass
class Check:
    id: str  # stable, e.g. "ci-gate-tests"
    category: str  # e.g. "CI/CD"
    name: str  # short title
    level: int  # 1..5, the level this check gates
    tier: Tier
    statement: str  # what must be true, as an invariant
    verify: str  # how it is verified (human-readable rule)
    fix: str  # direction for remediation
    run: Callable[[Context], Result]
    depends_on: list[str] = field(default_factory=list)
    on_unmet: str = "inconclusive"  # inconclusive | fail | na — when a prerequisite does not pass
    kinds: set[str] | None = None  # repo kinds the check applies to; None = all


@dataclass
class Outcome:
    check: Check
    result: Result


# ---------------------------------------------------------------- level rule

MIN_COVERAGE = (4, 5)  # decided / applicable >= 80%
MAX_FAILURE = (1, 10)  # failed / applicable <= 10%


@dataclass
class LevelFigures:
    level: int
    applicable: int
    decided: int
    failed: int
    passed: int
    verdict: str

    @property
    def coverage(self) -> float | None:
        return self.decided / self.applicable if self.applicable else None

    @property
    def failure_rate(self) -> float | None:
        return self.failed / self.applicable if self.applicable else None


def level_figures(outcomes: list[Outcome], level: int) -> LevelFigures:
    at = [o for o in outcomes if o.check.level == level and o.result.status != Status.NA]
    decided = sum(1 for o in at if o.result.status in DECIDED)
    failed = sum(1 for o in at if o.result.status == Status.FAIL)
    passed = sum(1 for o in at if o.result.status == Status.PASS)
    n = len(at)
    # Integer maths keeps the 80% / 10% boundaries exact.
    if not n:
        verdict = "no applicable check"
    elif decided * MIN_COVERAGE[1] < n * MIN_COVERAGE[0]:
        verdict = "not enough coverage"
    elif failed * MAX_FAILURE[1] > n * MAX_FAILURE[0]:
        verdict = "too many failures"
    else:
        verdict = "reached"
    return LevelFigures(level, n, decided, failed, passed, verdict)


def compute_level(outcomes: list[Outcome]) -> tuple[int, list[LevelFigures]]:
    """Returns (gates_cleared, figures): the highest level whose criteria hold, every lower one included.

    A level's criteria hold when coverage >= 80% and failure rate <= 10% of its applicable checks.
    A level with no applicable check is skipped in the chain (it neither blocks nor counts), except
    Level 1. The displayed level is `display_level(gates_cleared)`.
    """
    figs = [level_figures(outcomes, lv) for lv in range(1, 6)]
    reached, blocked = 0, False
    for f in figs:
        if f.verdict == "no applicable check" and f.level > 1:
            continue  # skipped in the chain
        if blocked:
            if f.verdict == "reached":
                f.verdict = "lower level not reached"
            continue
        if f.verdict == "reached":
            reached = f.level
        else:
            blocked = True
    return reached, figs


def display_level(gates_cleared: int) -> int:
    """Every repository starts at Level 1; clearing Level n's criteria moves it to Level n+1 (max 5)."""
    return min(5, gates_cleared + 1)
