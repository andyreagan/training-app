"""
Power profile: the merged power curve of many rides plus the FTP it implies.

Pure Python — no Django imports.  This module only composes two models:
``engine.power_curve`` (the curve) and ``engine.ftp`` (the estimate).  To
change either one, edit that module, not this one.
"""

from __future__ import annotations

import datetime
from dataclasses import dataclass, field

from engine.ftp import FTPEstimate, estimate_ftp_from_curve
from engine.power_curve import ActivityCurveInput, MergedCurvePoint, merge_power_curves


@dataclass
class PowerProfile:
    """A merged power curve across multiple activities with FTP estimate."""

    curve: list[MergedCurvePoint]
    ftp_estimate: FTPEstimate | None
    activity_count: int
    date_range: tuple[datetime.date, datetime.date]
    # Per-activity curves for overlay display
    activity_curves: list[ActivityCurveInput] = field(default_factory=list)


def build_power_profile(
    activity_inputs: list[ActivityCurveInput],
    ftp_method: str | None = None,
) -> PowerProfile:
    """
    Build a complete power profile from multiple activities.

    Merges all per-activity curves into a best-of curve, estimates FTP
    from the merged curve (with one named method, or the lowest of all when
    ``ftp_method`` is None), and packages everything for display.
    """
    if not activity_inputs:
        return PowerProfile(
            curve=[],
            ftp_estimate=None,
            activity_count=0,
            date_range=(datetime.date.today(), datetime.date.today()),
            activity_curves=[],
        )

    merged = merge_power_curves(activity_inputs)
    ftp_est = estimate_ftp_from_curve(merged, ftp_method)

    dates = [inp.date for inp in activity_inputs]
    return PowerProfile(
        curve=merged,
        ftp_estimate=ftp_est,
        activity_count=len(activity_inputs),
        date_range=(min(dates), max(dates)),
        activity_curves=activity_inputs,
    )
