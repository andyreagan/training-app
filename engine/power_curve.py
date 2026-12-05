"""
Mean-maximal power curve.

Pure Python — no Django imports.  Takes raw watts arrays in, returns
curves out.

Mean-maximal power curve:
    For each duration d from 1 s to the full ride length, the highest
    average power sustained for any contiguous d-second window.  This is
    the standard "power curve" or "power-duration curve."

Merged curve:
    The best-of curve across many rides, with each point attributed to
    the ride it came from.

Rolling average:
    A simple moving average used to smooth the raw power trace for
    display.  Not the same as NP (see ``engine.tss``).

FTP estimation from a curve lives in ``engine.ftp``; the packaged
curve + FTP "power profile" lives in ``engine.power_profile``.
"""

from __future__ import annotations

import datetime
from dataclasses import dataclass


@dataclass
class PowerCurvePoint:
    """One point on the mean-maximal power curve."""

    duration_seconds: int
    watts: float


# ── Rolling average ───────────────────────────────────────────────────────────


def compute_rolling_average(
    watts: list[int | float],
    window_seconds: int = 30,
    sample_rate: int = 1,
) -> list[float]:
    """
    Compute a simple moving average of the power trace.

    Parameters
    ----------
    watts : list
        Raw power values, one per sample.
    window_seconds : int
        Smoothing window in seconds.
    sample_rate : int
        Samples per second (1 for 1-Hz data, which is standard).

    Returns
    -------
    list[float]
        Smoothed power values, same length as input.  The first
        ``window - 1`` values use a shorter window (expanding).
    """
    if not watts:
        return []

    window = window_seconds * sample_rate
    n = len(watts)
    result = [0.0] * n

    # Prefix sum for O(n) sliding window
    prefix = [0.0] * (n + 1)
    for i in range(n):
        prefix[i + 1] = prefix[i] + watts[i]

    for i in range(n):
        lo = max(0, i - window + 1)
        count = i - lo + 1
        result[i] = round((prefix[i + 1] - prefix[lo]) / count, 1)

    return result


# ── Mean-maximal power curve ──────────────────────────────────────────────────


# Standard durations to sample (seconds).  These are the conventional
# points shown on a power curve chart.  We always compute them plus
# the full ride duration.
CURVE_DURATIONS = [
    1,
    2,
    5,
    10,
    15,
    20,
    30,
    45,
    60,
    90,
    120,
    180,
    240,
    300,
    360,
    480,
    600,
    720,
    900,
    1200,
    1800,
    2400,
    3600,
    4800,
    5400,
    7200,
]


def compute_power_curve(
    watts: list[int | float],
    sample_rate: int = 1,
    durations: list[int] | None = None,
) -> list[PowerCurvePoint]:
    """
    Compute the mean-maximal power curve.

    For each target duration, finds the highest average power over any
    contiguous window of that length.

    Parameters
    ----------
    watts : list
        Raw power values at ``sample_rate`` Hz.
    sample_rate : int
        Samples per second.
    durations : list[int], optional
        Specific durations (in seconds) to compute.  Defaults to
        ``CURVE_DURATIONS`` filtered to the ride length.

    Returns
    -------
    list[PowerCurvePoint]
        Sorted by duration ascending.
    """
    if not watts:
        return []

    n = len(watts)
    total_seconds = n // sample_rate

    if durations is None:
        durations = [d for d in CURVE_DURATIONS if d <= total_seconds]
        # Always include the full ride
        if total_seconds not in durations and total_seconds > 0:
            durations.append(total_seconds)
        durations.sort()

    if not durations:
        return []

    # Prefix sum for O(n) per duration
    prefix = [0.0] * (n + 1)
    for i in range(n):
        prefix[i + 1] = prefix[i] + watts[i]

    result: list[PowerCurvePoint] = []
    for dur_sec in durations:
        window = dur_sec * sample_rate
        if window > n:
            continue

        best = 0.0
        for i in range(window, n + 1):
            avg = (prefix[i] - prefix[i - window]) / window
            if avg > best:
                best = avg

        result.append(
            PowerCurvePoint(
                duration_seconds=dur_sec,
                watts=round(best, 1),
            )
        )

    return result


# ── Multi-activity merged curve ─ ──────────────────────────────────────────────


@dataclass
class ActivityCurveInput:
    """Power curve from a single activity, with metadata for attribution."""

    date: datetime.date
    activity_name: str
    curve: list[PowerCurvePoint]
    perceived_effort: int | None = None
    tsb: float | None = None


@dataclass
class MergedCurvePoint:
    """One point on the merged (best-of-all-activities) power curve."""

    duration_seconds: int
    watts: float
    source_date: datetime.date
    source_name: str


def merge_power_curves(
    activity_inputs: list[ActivityCurveInput],
) -> list[MergedCurvePoint]:
    """
    Merge multiple per-activity power curves into a single best-of curve.

    For each duration, keeps the highest watts across all activities,
    with attribution to which activity it came from.

    Parameters
    ----------
    activity_inputs
        List of ActivityCurveInput, each containing a power curve
        from a single activity.

    Returns
    -------
    list[MergedCurvePoint]
        Sorted by duration ascending.  One point per unique duration
        seen across all input curves.  Never increases with duration.
    """
    if not activity_inputs:
        return []

    # For each duration, track the best watts and which activity it came from
    best: dict[int, tuple[float, datetime.date, str]] = {}
    for inp in activity_inputs:
        for point in inp.curve:
            existing = best.get(point.duration_seconds)
            if existing is None or point.watts > existing[0]:
                best[point.duration_seconds] = (point.watts, inp.date, inp.activity_name)

    # A power held for a longer duration was also held for every shorter one.
    # Rides contribute different durations (each adds its own full length), so
    # sweep from longest to shortest carrying the best value down; otherwise a
    # duration that only an easy ride reported shows up as a dip.
    carried: tuple[float, datetime.date, str] | None = None
    for dur in sorted(best, reverse=True):
        if carried is not None and carried[0] > best[dur][0]:
            best[dur] = carried
        else:
            carried = best[dur]

    return [
        MergedCurvePoint(
            duration_seconds=dur,
            watts=round(watts, 1),
            source_date=src_date,
            source_name=src_name,
        )
        for dur, (watts, src_date, src_name) in sorted(best.items())
    ]
