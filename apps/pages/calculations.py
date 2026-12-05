"""
The "how it is calculated" pages: one page per engine model.

``CALCULATIONS`` is the registry.  Each entry names the engine module it
explains, the template with the prose, and a function that builds the worked
example.  Examples are computed by calling the engine on every request, and
constants are read from the engine, so a page cannot disagree with the code.

To add a page: write ``templates/pages/calc/<slug>.html`` (extend
``pages/calc/_base.html``), write a context function here, and add one
``Calculation`` to ``CALCULATIONS``.  ``tests/views/test_calculations.py``
checks every entry renders and points at files that exist.
"""

from __future__ import annotations

import datetime
from collections.abc import Callable
from dataclasses import dataclass

from engine import banister, difficulty, ftp, hr, power_curve, progressions, tss
from engine.power_profile import build_power_profile


@dataclass(frozen=True)
class Calculation:
    slug: str
    title: str
    summary: str  # one line, shown in lists
    module: str  # path of the engine file this page explains
    tests: str  # path of its unit tests
    context: Callable[[], dict]

    @property
    def template(self) -> str:
        return f"pages/calc/{self.slug}.html"


# ── Shared example data ───────────────────────────────────────────────────────

EXAMPLE_FTP = 250
EXAMPLE_MAX_HR = 185
EXAMPLE_RESTING_HR = hr.DEFAULT_RESTING_HR

# (minutes, watts): a 75-minute ride with 4×8 min hard and a steady block.
EXAMPLE_RIDE_BLOCKS = [
    (10, 140),
    (8, 270),
    (4, 120),
    (8, 270),
    (4, 120),
    (8, 270),
    (4, 120),
    (8, 270),
    (5, 120),
    (11, 200),
    (5, 110),
]


def example_ride() -> list[int]:
    """The example ride as a 1 Hz power stream (constant power per block)."""
    watts: list[int] = []
    for minutes, w in EXAMPLE_RIDE_BLOCKS:
        watts.extend([w] * (minutes * 60))
    return watts


def _fmt_duration(seconds: int) -> str:
    if seconds < 60:
        return f"{seconds} s"
    if seconds < 3600:
        m, s = divmod(seconds, 60)
        return f"{m} min" if s == 0 else f"{m} min {s} s"
    h, rem = divmod(seconds, 3600)
    return f"{h} h" if rem == 0 else f"{h} h {rem // 60} min"


# ── Page contexts ─────────────────────────────────────────────────────────────


def tss_context() -> dict:
    watts = example_ride()
    seconds = len(watts)
    avg = sum(watts) / seconds
    np_ = tss.normalized_power(watts)
    result = tss.compute_power_tss(np_, EXAMPLE_FTP, seconds)
    by_avg = tss.compute_power_tss(avg, EXAMPLE_FTP, seconds)

    hour_table = []
    for pct in (50, 65, 75, 85, 90, 95, 100, 105):
        r = tss.compute_power_tss(EXAMPLE_FTP * pct / 100, EXAMPLE_FTP, 3600)
        hour_table.append({"pct": pct, "if": r.intensity_factor, "tss": r.tss})

    return {
        "ftp": EXAMPLE_FTP,
        "blocks": EXAMPLE_RIDE_BLOCKS,
        "minutes": seconds // 60,
        "seconds": seconds,
        "avg_power": round(avg, 1),
        "np": np_,
        "result": result,
        "tss_from_avg": by_avg.tss,
        "hour_table": hour_table,
    }


def hr_tss_context() -> dict:
    reserve = EXAMPLE_MAX_HR - EXAMPLE_RESTING_HR
    hour_table = []
    for pct in (50, 60, 70, 80, 90, 100):
        bpm = round(EXAMPLE_RESTING_HR + reserve * pct / 100)
        r = hr.compute_hr_tss(bpm, EXAMPLE_MAX_HR, 3600, EXAMPLE_RESTING_HR)
        hour_table.append({"pct": pct, "bpm": bpm, "tss": r.hr_tss})

    # Same average HR, steady versus uneven: the stream version scores the
    # uneven ride higher because of the exponential weighting.
    steady = [140] * 3600
    uneven = [120] * 1800 + [160] * 1800
    steady_r = hr.compute_hr_tss_from_stream(steady, EXAMPLE_MAX_HR, EXAMPLE_RESTING_HR)
    uneven_r = hr.compute_hr_tss_from_stream(uneven, EXAMPLE_MAX_HR, EXAMPLE_RESTING_HR)

    breakpoints = [
        {
            "pct": round(frac * 100),
            "bpm": round(EXAMPLE_RESTING_HR + reserve * frac),
            "effort": effort,
            "label": hr.EFFORT_LABELS[effort],
        }
        for frac, effort in hr.HR_EFFORT_BREAKPOINTS
    ]

    return {
        "max_hr": EXAMPLE_MAX_HR,
        "resting_hr": EXAMPLE_RESTING_HR,
        "default_resting_hr": hr.DEFAULT_RESTING_HR,
        "exponent": hr.TRIMP_EXPONENT,
        "scale": hr.HRTSS_SCALE,
        "hour_table": hour_table,
        "steady": steady_r,
        "uneven": uneven_r,
        "breakpoints": breakpoints,
    }


def fitness_fatigue_context() -> dict:
    # A rider settled at 40 TSS/day does six harder weeks, then two easy ones.
    start_load = 40.0
    build_week = {1: 80, 3: 100, 5: 70, 6: 150}  # weekday → TSS (Mon = 0)
    build_weeks, easy_weeks, easy_factor = 6, 2, 0.4
    start = datetime.date(2026, 1, 5)  # a Monday
    inputs = []
    for d in range((build_weeks + easy_weeks) * 7):
        day = start + datetime.timedelta(days=d)
        load = build_week.get(day.weekday(), 0)
        if d >= build_weeks * 7:
            load = round(load * easy_factor)
        inputs.append(banister.TSSInput(date=day, tss=load))
    days = banister.compute(inputs, initial_ctl=start_load, initial_atl=start_load)

    weekly = []
    for w in range(build_weeks + easy_weeks):
        last = days[w * 7 + 6]
        weekly.append(
            {
                "week": w + 1,
                "tss": round(sum(m.tss for m in days[w * 7 : w * 7 + 7])),
                "ctl": last.ctl,
                "atl": last.atl,
                "tsb": last.tsb,
                "zone": banister.tsb_zone(last.tsb),
            }
        )

    return {
        "ctl_tau": int(banister.CTL_TAU),
        "atl_tau": int(banister.ATL_TAU),
        "tsb_zones": banister.TSB_ZONES,
        "start_load": int(start_load),
        "build_rides": list(build_week.values()),
        "build_weeks": build_weeks,
        "easy_weeks": easy_weeks,
        "easy_pct": round(easy_factor * 100),
        "first_ride": days[1],  # Tuesday of week 1
        "weekly": weekly,
        "chart": {
            "labels": [f"wk {d // 7 + 1}" if d % 7 == 0 else "" for d in range(len(days))],
            "ctl": [m.ctl for m in days],
            "atl": [m.atl for m in days],
            "tsb": [m.tsb for m in days],
        },
    }


def power_curve_context() -> dict:
    watts = example_ride()
    curve = power_curve.compute_power_curve(watts)
    shown = {5, 60, 300, 480, 1200, 1800, 3600, len(watts)}
    rows = [
        {"duration": _fmt_duration(p.duration_seconds), "watts": round(p.watts)}
        for p in curve
        if p.duration_seconds in shown
    ]

    # A second, shorter and punchier ride to show the merge.
    sprint_ride = [130] * 600 + [600] * 15 + [130] * 300 + [330] * 300 + [130] * 585
    rides = [
        power_curve.ActivityCurveInput(datetime.date(2026, 3, 3), "Intervals (4×8)", curve),
        power_curve.ActivityCurveInput(
            datetime.date(2026, 3, 7),
            "Short ride with a sprint",
            power_curve.compute_power_curve(sprint_ride),
        ),
    ]
    merged = power_curve.merge_power_curves(rides)
    merged_shown = {5, 15, 60, 300, 480, 1200, 1800, 3600}
    merged_rows = [
        {
            "duration": _fmt_duration(p.duration_seconds),
            "watts": round(p.watts),
            "source": p.source_name,
        }
        for p in merged
        if p.duration_seconds in merged_shown
    ]

    return {
        "blocks": EXAMPLE_RIDE_BLOCKS,
        "durations": [_fmt_duration(d) for d in power_curve.CURVE_DURATIONS],
        "rows": rows,
        "sprint_minutes": len(sprint_ride) // 60,
        "merged_rows": merged_rows,
    }


def ftp_context() -> dict:
    watts = example_ride()
    curve = power_curve.compute_power_curve(watts)
    best = {p.duration_seconds: p.watts for p in curve}
    per_method = []
    for m in ftp.METHODS:
        est = m.estimate(best)
        per_method.append(
            {
                "name": m.name,
                "description": m.description,
                "durations": ", ".join(_fmt_duration(d) for d in m.durations),
                "raw": round(est.raw_power) if est else None,
                "ftp": est.ftp if est else None,
            }
        )
    chosen = ftp.estimate_ftp(watts)

    profile = build_power_profile(
        [power_curve.ActivityCurveInput(datetime.date(2026, 3, 3), "Intervals (4×8)", curve)]
    )

    reserve = EXAMPLE_MAX_HR - EXAMPLE_RESTING_HR
    hr_rows = []
    for pct in (45, 50, 60, 70, 80, 85, 90, 94, 95, 100):
        bpm = round(EXAMPLE_RESTING_HR + reserve * pct / 100)
        adj = ftp.adjust_ftp_for_hr(chosen.ftp, bpm, EXAMPLE_MAX_HR, EXAMPLE_RESTING_HR)
        hr_rows.append(
            {
                "pct": pct,
                "bpm": bpm,
                "adjusted": adj.ftp_adjusted if adj else None,
                "scale": round(adj.ftp_adjusted / adj.ftp_raw, 2) if adj else None,
                "confidence": adj.confidence if adj else None,
            }
        )

    return {
        "blocks": EXAMPLE_RIDE_BLOCKS,
        "methods": per_method,
        "chosen": chosen,
        "profile_matches": profile.ftp_estimate == chosen,
        "max_hr": EXAMPLE_MAX_HR,
        "resting_hr": EXAMPLE_RESTING_HR,
        "hr_rows": hr_rows,
        "hr_min_pct": round(ftp.HR_MIN_FRACTION * 100),
        "hr_no_adjust_pct": round(ftp.HR_NO_ADJUST_FRACTION * 100),
        "hr_max_scale_pct": round((ftp.HR_MAX_SCALE - 1) * 100),
    }


def difficulty_context() -> dict:
    gaps = (-2.0, -1.0, 0.0, 1.0, 2.0)
    tsbs = (15, 0, -15, -30)
    grid = []
    for tsb_value in tsbs:
        cells = []
        for gap in gaps:
            p = difficulty.predict(5.0 + gap, 5.0, tsb=tsb_value, intended_effort=5)
            cells.append(
                {
                    "label": p.most_likely_label,
                    "pct": p.most_likely_pct,
                    "color": difficulty.DIFFICULTY_COLORS[p.most_likely],
                }
            )
        grid.append({"tsb": tsb_value, "cells": cells})

    example = difficulty.predict(5.5, 5.0, tsb=-12, intended_effort=8)

    return {
        "labels": difficulty.DIFFICULTY_LABELS,
        "center": difficulty.CENTER_LEVEL,
        "tsb_per_level": int(difficulty.TSB_PER_LEVEL),
        "effort_shift": difficulty.EFFORT_SHIFT_PER_POINT,
        "temperature": difficulty.TEMPERATURE,
        "gaps": gaps,
        "grid": grid,
        "example": example.to_dict(),
        "example_center": round(
            difficulty.CENTER_LEVEL
            + 0.5
            + 12 / difficulty.TSB_PER_LEVEL
            + 3 * difficulty.EFFORT_SHIFT_PER_POINT,
            2,
        ),
    }


def progressions_context() -> dict:
    zones = []
    for category, ladder in progressions.LADDERS.items():
        low, high = progressions.ZONE_POWER[category]
        rungs = []
        for step, rung in progressions.all_rungs(category):
            rungs.append(
                {
                    "step": step,
                    "score": rung.score,
                    "summary": rung.summary(),
                    "note": rung.note,
                    "minutes": progressions.compute_total_duration_minutes(category, rung.score),
                    "tss": progressions.compute_tss_estimate(category, rung.score),
                }
            )
        zones.append(
            {
                "key": category,
                "label": category.replace("_", " ").title().replace("Vo2Max", "VO2max"),
                "power": f"{low}–{high}%",
                "rungs": rungs,
                "count": len(ladder),
            }
        )

    example_category, example_score = "vo2max", 3.7
    step, rung = progressions.rung_for_score(example_category, example_score)
    nxt = progressions.next_rung(example_category, example_score)
    return {
        "zones": zones,
        "example": {
            "score": example_score,
            "step": step,
            "summary": rung.summary(),
            "threshold": rung.score,
            "next_summary": nxt[1].summary() if nxt else None,
            "next_threshold": nxt[1].score if nxt else None,
            "structure": progressions.compute_structure(example_category, example_score),
            "minutes": progressions.compute_total_duration_minutes(example_category, example_score),
            "tss": progressions.compute_tss_estimate(example_category, example_score),
        },
        "score_bands": [(s, progressions.score_label(s)) for s in (1.0, 2.0, 4.0, 6.0, 8.0, 9.5)],
    }


# ── Registry ──────────────────────────────────────────────────────────────────

CALCULATIONS: list[Calculation] = [
    Calculation(
        slug="progressions",
        title="Progression ladders",
        summary="How a zone and a score from 1 to 10 become an interval workout.",
        module="engine/progressions.py",
        tests="tests/unit/test_progressions.py",
        context=progressions_context,
    ),
    Calculation(
        slug="tss",
        title="Training load from power (TSS)",
        summary="Normalized power, intensity factor and Training Stress Score.",
        module="engine/tss.py",
        tests="tests/unit/test_tss.py",
        context=tss_context,
    ),
    Calculation(
        slug="hr-tss",
        title="Training load from heart rate",
        summary="hrTSS for rides without a power meter, and effort estimated from HR.",
        module="engine/hr.py",
        tests="tests/unit/test_hr.py",
        context=hr_tss_context,
    ),
    Calculation(
        slug="fitness-fatigue",
        title="Fitness, fatigue and form",
        summary="CTL, ATL and TSB from daily training load.",
        module="engine/banister.py",
        tests="tests/unit/test_banister.py",
        context=fitness_fatigue_context,
    ),
    Calculation(
        slug="power-curve",
        title="Power curve",
        summary="Best average power for each duration, for one ride or many.",
        module="engine/power_curve.py",
        tests="tests/unit/test_power_curve.py",
        context=power_curve_context,
    ),
    Calculation(
        slug="ftp",
        title="FTP estimate",
        summary="FTP estimated from best 20- and 60-minute power, and the heart-rate adjustment.",
        module="engine/ftp.py",
        tests="tests/unit/test_ftp.py",
        context=ftp_context,
    ),
    Calculation(
        slug="difficulty",
        title="Predicted difficulty",
        summary="How hard a workout is expected to feel on a given day.",
        module="engine/difficulty.py",
        tests="tests/unit/test_difficulty.py",
        context=difficulty_context,
    ),
]

BY_SLUG = {c.slug: c for c in CALCULATIONS}
