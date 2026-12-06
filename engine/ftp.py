"""
FTP estimation.

Pure Python — no Django imports.  Everything the app knows about guessing
Functional Threshold Power is in this file:

  1. From power — a list of estimation methods (``METHODS``).  Each one looks
     at best average power by duration and returns an estimate, or None if
     the data does not support it.  ``estimate_ftp`` (one ride's watts) and
     ``estimate_ftp_from_curve`` (a pre-computed or merged curve) take an
     optional ``method`` name.  Without one they run every method and return
     the most conservative (lowest) result.  Riders pick a method on their
     profile page.

  2. HR adjustment — ``adjust_ftp_for_hr`` scales a power-based estimate up
     when heart rate says the effort was submaximal.

Adding a method
───────────────
Write a function ``(best: dict[int, float]) -> FTPEstimate | None`` where
``best`` maps duration in seconds to best average watts, wrap it in an
``FTPMethod`` with a one-line description and the durations it needs, and
append it to ``METHODS``.
Nothing outside this file has to change; tests go in
``tests/unit/test_ftp.py``.

Built-in methods
────────────────
20min_95pct   best 20-minute power × 0.95 (the classic test protocol)
60min_best    best 60-minute power, taken as FTP directly
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Protocol

from engine.hr import DEFAULT_RESTING_HR
from engine.power_curve import compute_power_curve


@dataclass
class FTPEstimate:
    """An FTP estimate derived from best power over some duration."""

    ftp: int
    method: str  # the FTPMethod name, e.g. "20min_95pct"
    duration_seconds: int
    raw_power: float  # the actual best power for that duration


@dataclass(frozen=True)
class FTPMethod:
    """One way of turning best-power-by-duration into an FTP estimate."""

    name: str
    description: str  # one line, shown on the site's FTP page
    durations: tuple[int, ...]  # seconds; the curve points this method reads
    estimate: Callable[[dict[int, float]], FTPEstimate | None]


class CurvePoint(Protocol):
    """Anything with a duration and a power: PowerCurvePoint, MergedCurvePoint."""

    duration_seconds: int
    watts: float


# ── Methods ───────────────────────────────────────────────────────────────────

_TWENTY_MIN = 20 * 60
_SIXTY_MIN = 60 * 60


def _twenty_minute(best: dict[int, float]) -> FTPEstimate | None:
    watts = best.get(_TWENTY_MIN)
    if not watts:
        return None
    return FTPEstimate(
        ftp=round(watts * 0.95),
        method="20min_95pct",
        duration_seconds=_TWENTY_MIN,
        raw_power=watts,
    )


def _sixty_minute(best: dict[int, float]) -> FTPEstimate | None:
    watts = best.get(_SIXTY_MIN)
    if not watts:
        return None
    return FTPEstimate(
        ftp=round(watts),
        method="60min_best",
        duration_seconds=_SIXTY_MIN,
        raw_power=watts,
    )


METHODS: list[FTPMethod] = [
    FTPMethod(
        "20min_95pct",
        "95% of best 20-minute power (the classic test protocol)",
        (_TWENTY_MIN,),
        _twenty_minute,
    ),
    FTPMethod(
        "60min_best",
        "Best 60-minute power, taken as FTP directly",
        (_SIXTY_MIN,),
        _sixty_minute,
    ),
]


# ── Estimation from power ─────────────────────────────────────────────────────


def method_names() -> list[str]:
    return [m.name for m in METHODS]


def _selected(method: str | None) -> list[FTPMethod]:
    """All methods, or the one named.  Unknown names are an error."""
    if not method:
        return list(METHODS)
    chosen = [m for m in METHODS if m.name == method]
    if not chosen:
        raise ValueError(f"Unknown FTP method {method!r}; known: {method_names()}")
    return chosen


def estimate_ftp_from_best(best: dict[int, float], method: str | None = None) -> FTPEstimate | None:
    """
    Estimate FTP from ``{duration_seconds: best_watts}``.

    With ``method=None`` every method runs and the most conservative (lowest)
    estimate wins.  With a method name only that method runs.  Returns None
    if the data does not support any selected method.
    """
    estimates = [e for m in _selected(method) if (e := m.estimate(best)) is not None]
    if not estimates:
        return None
    return min(estimates, key=lambda e: e.ftp)


def estimate_ftp_from_curve(
    curve: Iterable[CurvePoint], method: str | None = None
) -> FTPEstimate | None:
    """
    Estimate FTP from a pre-computed power curve (single ride or merged).

    Returns None if the curve has none of the durations the selected methods
    need (with the built-in methods: no 20-minute point).
    """
    return estimate_ftp_from_best({p.duration_seconds: p.watts for p in curve}, method)


def estimate_ftp(
    watts: list[int | float],
    sample_rate: int = 1,
    method: str | None = None,
) -> FTPEstimate | None:
    """
    Estimate FTP from one ride's power trace.

    Computes only the curve durations the selected methods ask for and that
    the ride is long enough to contain.  Returns None if the ride is too
    short for all of them (with the built-in methods: under 20 minutes).
    """
    total_seconds = len(watts) // sample_rate
    needed = sorted({d for m in _selected(method) for d in m.durations if d <= total_seconds})
    if not needed:
        return None
    curve = compute_power_curve(watts, sample_rate=sample_rate, durations=needed)
    return estimate_ftp_from_curve(curve, method)


# ── HR adjustment ─────────────────────────────────────────────────────────────

HR_MIN_FRACTION = 0.50  # below this the ride was too easy to say anything
HR_MAX_SCALE = 1.15  # never scale an estimate up by more than this


@dataclass
class HrAdjustedFTP:
    """FTP estimate adjusted for submaximal effort based on HR."""

    ftp_raw: int  # FTP from power alone
    ftp_adjusted: int  # FTP scaled up for submaximal effort
    hr_fraction: float  # how hard they were working (0–1)
    confidence: str  # "high", "medium", "low"
    method: str

    @property
    def hr_percent(self) -> int:
        """hr_fraction as a whole percentage, for display."""
        return round(self.hr_fraction * 100)


def adjust_ftp_for_hr(
    ftp_raw: int,
    avg_hr: float,
    max_hr: int,
    resting_hr: int = DEFAULT_RESTING_HR,
    max_scale: float = HR_MAX_SCALE,
) -> HrAdjustedFTP | None:
    """
    Adjust an FTP estimate based on how hard the rider was working.

    If the rider held a given power at only 80% of their HR reserve,
    they weren't at maximal effort — true FTP is likely higher.

    The adjustment scales the raw FTP up smoothly as HR fraction falls
    below 1.0, capped at ``max_scale`` (default 1.15x).

    Confidence levels:
      high   — HR fraction ≥ 0.90 (near all-out, minimal adjustment needed)
      medium — HR fraction 0.75–0.90 (moderate adjustment)
      low    — HR fraction < 0.75 (large adjustment, less reliable)

    Returns None if inputs are invalid.
    """
    if not ftp_raw or not avg_hr or not max_hr or max_hr <= resting_hr:
        return None

    hr_reserve = max_hr - resting_hr
    hr_fraction = (avg_hr - resting_hr) / hr_reserve
    hr_fraction = max(0.0, min(1.0, hr_fraction))

    if hr_fraction < HR_MIN_FRACTION:
        # Too easy to meaningfully estimate FTP
        return None

    # scale = 1 / (0.3 + 0.7 × hr_fraction), capped at max_scale.  Continuous:
    # 1.00 → 1.00, 0.95 → 1.04, 0.90 → 1.08, 0.85 → 1.12, about 0.81 and
    # below → the default cap of 1.15.
    scale = min(max_scale, 1.0 / (0.3 + 0.7 * hr_fraction))

    ftp_adjusted = round(ftp_raw * scale)

    if hr_fraction >= 0.90:
        confidence = "high"
    elif hr_fraction >= 0.75:
        confidence = "medium"
    else:
        confidence = "low"

    return HrAdjustedFTP(
        ftp_raw=ftp_raw,
        ftp_adjusted=ftp_adjusted,
        hr_fraction=round(hr_fraction, 3),
        confidence=confidence,
        method="hr_adjusted",
    )
