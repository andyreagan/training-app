"""
Scoring activities with the engine's load models.

An ``Activity`` stores one load number plus which model produced it, at
which model version, and when (``load``, ``load_model``,
``load_model_version``, ``load_scored_at``).  This module is the only place
that writes those fields.

Re-scoring is safe to run at any time: it recomputes from what is stored on
the activity (power summary, HR, HR stream) and the rider's settings as of
the ride date.  A load that was entered by hand (``load`` set, ``load_model``
blank) is never touched.
"""

from __future__ import annotations

from django.utils import timezone

from engine import load as load_engine
from engine.hr import DEFAULT_RESTING_HR

from .models import Activity

SCORE_FIELDS = ["load", "load_model", "load_model_version", "load_scored_at", "intensity_factor"]


def is_hand_entered(activity: Activity) -> bool:
    return activity.load is not None and not activity.load_model


def score_activity(activity: Activity, user=None) -> list[str]:
    """
    Score *activity* in place with the rider's chosen model (or the default
    order).  Returns the names of the fields that changed; does not save.
    """
    if is_hand_entered(activity):
        return []
    user = user or activity.user

    ride = load_engine.RideInput(
        duration_seconds=activity.duration_seconds,
        normalized_power=activity.normalized_power,
        average_watts=activity.average_watts,
        average_hr=activity.average_hr,
        heartrate=(activity.hr_data or {}).get("heartrate") or None,
    )
    athlete = load_engine.AthleteInput(
        ftp=user.ftp_on_date(activity.start_datetime.date()),
        max_hr=user.max_hr,
        resting_hr=user.resting_hr or DEFAULT_RESTING_HR,
    )
    result = load_engine.score(ride, athlete, model=user.load_model or None)

    new = {
        "load": result.load if result else None,
        "load_model": result.model if result else "",
        "load_model_version": result.version if result else None,
        "intensity_factor": result.intensity_factor if result else None,
    }
    if all(getattr(activity, k) == v for k, v in new.items()):
        return []
    for k, v in new.items():
        setattr(activity, k, v)
    activity.load_scored_at = timezone.now()
    return list(SCORE_FIELDS)


def is_stale(activity: Activity) -> bool:
    """Scored by a model, but not by that model's current version."""
    return bool(activity.load_model) and not load_engine.is_current(
        activity.load_model, activity.load_model_version
    )


def rescore_user(user, only_stale: bool = False) -> int:
    """
    Re-score a rider's activities.  Returns how many changed.

    Call after anything that changes the inputs: the rider's load model, FTP
    history, max or resting HR.  With ``only_stale`` only activities whose
    stored model version is out of date are looked at.
    """
    changed = 0
    for activity in Activity.objects.filter(user=user).iterator(chunk_size=200):
        if only_stale and not is_stale(activity):
            continue
        fields = score_activity(activity, user)
        if fields:
            activity.save(update_fields=fields)
            changed += 1
    return changed
