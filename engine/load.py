"""
Training-load models: one registry, one way to score a ride.

Pure Python — no Django imports.  A load model turns one ride into one
number on the TSS scale (an hour at threshold = 100).  The maths for each
model lives in its own module (``engine.tss``, ``engine.hr``); this module
only names them, versions them, and picks between them.

Every score says which model produced it and at which version, so the app
can store that beside the number and re-score later when a model improves.

Adding a model
──────────────
Write a function ``(ride: RideInput, athlete: AthleteInput) -> LoadScore |
None`` (None when the ride lacks what the model needs), wrap it in a
``LoadModel`` and append it to ``MODELS``.  It then appears as a choice on
the profile page.  Position matters: with no model chosen, models are tried
in list order and the first one that can score the ride wins.

Changing a model
────────────────
If a change alters the numbers a model produces, raise its ``version``.
Stored scores with an older version are then picked up by
``manage.py rescore --stale``.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass

from engine.hr import DEFAULT_RESTING_HR, compute_hr_tss, compute_hr_tss_from_stream
from engine.tss import compute_power_tss


@dataclass(frozen=True)
class RideInput:
    """What a model may look at.  Everything except duration is optional."""

    duration_seconds: float
    normalized_power: float | None = None
    average_watts: float | None = None
    average_hr: float | None = None
    heartrate: Sequence[int | float] | None = None  # 1 Hz stream


@dataclass(frozen=True)
class AthleteInput:
    ftp: float | None = None  # as of the ride date
    max_hr: int | None = None
    resting_hr: int = DEFAULT_RESTING_HR


@dataclass(frozen=True)
class LoadScore:
    load: float
    model: str
    version: int
    intensity_factor: float | None = None  # power models only


@dataclass(frozen=True)
class LoadModel:
    name: str
    version: int
    description: str  # one line, shown on the profile page and the site
    needs: str  # what a ride must have, in words
    score: Callable[[RideInput, AthleteInput], LoadScore | None]


# ── Models ────────────────────────────────────────────────────────────────────


def _power_np(ride: RideInput, athlete: AthleteInput) -> LoadScore | None:
    power = ride.normalized_power or ride.average_watts
    result = compute_power_tss(power, athlete.ftp, ride.duration_seconds)
    if result is None:
        return None
    return LoadScore(result.tss, "power_np", 1, intensity_factor=result.intensity_factor)


def _hr_trimp(ride: RideInput, athlete: AthleteInput) -> LoadScore | None:
    if not athlete.max_hr:
        return None
    result = None
    if ride.heartrate:
        result = compute_hr_tss_from_stream(ride.heartrate, athlete.max_hr, athlete.resting_hr)
    elif ride.average_hr:
        result = compute_hr_tss(
            ride.average_hr, athlete.max_hr, int(ride.duration_seconds), athlete.resting_hr
        )
    if result is None:
        return None
    return LoadScore(result.hr_tss, "hr_trimp", 1)


MODELS: list[LoadModel] = [
    LoadModel(
        "power_np",
        1,
        "TSS from normalized power and FTP",
        "power and an FTP on the ride date",
        _power_np,
    ),
    LoadModel(
        "hr_trimp",
        1,
        "hrTSS from heart rate (TRIMP)",
        "heart rate and a max HR on the profile",
        _hr_trimp,
    ),
]


# ── Scoring ───────────────────────────────────────────────────────────────────


def model_names() -> list[str]:
    return [m.name for m in MODELS]


def get_model(name: str) -> LoadModel:
    for m in MODELS:
        if m.name == name:
            return m
    raise ValueError(f"Unknown load model {name!r}; known: {model_names()}")


def score(ride: RideInput, athlete: AthleteInput, model: str | None = None) -> LoadScore | None:
    """
    Score one ride.

    With ``model=None`` the models are tried in ``MODELS`` order and the first
    that can score the ride wins (power when there is power, otherwise heart
    rate).  With a model name only that model is used.  Returns None when no
    selected model can score the ride.
    """
    candidates = [get_model(model)] if model else MODELS
    for m in candidates:
        result = m.score(ride, athlete)
        if result is not None:
            return result
    return None


def is_current(model: str, version: int | None) -> bool:
    """Whether a stored (model, version) pair matches the model as it is now."""
    return model in model_names() and get_model(model).version == version
