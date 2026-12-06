"""
Database reads for the fatigue module.

This is the ONLY file in apps/fatigue/ that touches other apps' models.
It turns rows into the plain inputs the ``engine`` functions expect.
"""

import datetime
from collections import defaultdict

from django.db.models import F, Sum
from django.db.models.functions import Coalesce

from apps.integrations.models import Activity
from apps.scheduler.models import ScheduledWorkout
from engine.banister import TSSInput, compute
from engine.power_curve import ActivityCurveInput, compute_power_curve

# Days of history fed to the model before the first day we report, so CTL
# (42-day time constant) has settled by then.
WARMUP_DAYS = 60


def _actual_daily_tss(user, start_date, end_date) -> list[TSSInput]:
    """One TSSInput per day with activities; power TSS, else HR TSS."""
    rows = (
        Activity.objects.filter(
            user=user,
            start_datetime__date__gte=start_date,
            start_datetime__date__lte=end_date,
        )
        .exclude(tss__isnull=True, hr_tss__isnull=True)
        .annotate(effective_tss=Coalesce(F("tss"), F("hr_tss")))
        .values("start_datetime__date")
        .annotate(day_tss=Sum("effective_tss"))
        .order_by("start_datetime__date")
    )
    return [
        TSSInput(date=row["start_datetime__date"], tss=row["day_tss"], source="actual")
        for row in rows
    ]


def collect_daily_tss(user, start_date, end_date) -> list[TSSInput]:
    """
    Merge actual TSS from completed activities and estimated TSS from
    scheduled workouts into a unified list of TSSInput.

    A day with a recorded activity uses the actual number; the planned
    estimate is only used on days with nothing recorded.
    """
    today = datetime.date.today()
    inputs = _actual_daily_tss(user, start_date, min(end_date, today))
    actual_dates = {inp.date for inp in inputs}

    planned_qs = ScheduledWorkout.objects.filter(
        user=user,
        date__gte=start_date,
        date__lte=end_date,
        completed=False,
    ).select_related("workout")

    planned_by_day: dict[datetime.date, float] = defaultdict(float)
    for sw in planned_qs:
        if sw.date not in actual_dates:
            planned_by_day[sw.date] += sw.workout.tss_estimate

    for dt, tss in planned_by_day.items():
        inputs.append(TSSInput(date=dt, tss=tss, source="planned"))

    return inputs


def daily_metrics(user, start_date, end_date):
    """
    CTL/ATL/TSB for every day in [start_date, end_date], actual + planned.

    Returns a list of ``engine.banister.DayMetrics``.
    """
    data_start = start_date - datetime.timedelta(days=WARMUP_DAYS)
    metrics = compute(
        collect_daily_tss(user, data_start, end_date),
        ctl_tau=user.ctl_days,
        atl_tau=user.atl_days,
    )
    return [m for m in metrics if m.date >= start_date]


def tsb_by_date(user, start_date, end_date) -> dict[datetime.date, float]:
    """{date: TSB} over a range, including planned workouts."""
    return {m.date: m.tsb for m in daily_metrics(user, start_date, end_date)}


def tsb_for_date(user, target_date) -> float:
    """TSB on a specific date from recorded activities only (no planned load)."""
    start = target_date - datetime.timedelta(days=WARMUP_DAYS + 42)
    inputs = _actual_daily_tss(user, start, target_date)
    if not inputs:
        return 0.0

    metrics = compute(inputs, ctl_tau=user.ctl_days, atl_tau=user.atl_days)
    for m in reversed(metrics):
        if m.date <= target_date:
            return m.tsb
    return 0.0


def collect_activity_curves(user, start_date, end_date) -> list[ActivityCurveInput]:
    """
    Build ActivityCurveInput list from activities with power data in a range.
    """
    activities = Activity.objects.filter(
        user=user,
        start_datetime__date__gte=start_date,
        start_datetime__date__lte=end_date,
        power_data__isnull=False,
    ).order_by("start_datetime")

    result: list[ActivityCurveInput] = []
    for act in activities:
        watts = act.power_data.get("watts", [])
        if not watts:
            continue
        curve = compute_power_curve(watts)
        if not curve:
            continue
        tsb = tsb_for_date(user, act.start_datetime.date())
        result.append(
            ActivityCurveInput(
                date=act.start_datetime.date(),
                activity_name=act.name,
                curve=curve,
                perceived_effort=act.perceived_effort,
                tsb=tsb,
            )
        )
    return result
