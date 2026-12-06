"""
Demo data.

``reset_demo`` deletes everything the demo user owns and rebuilds a fixed,
made-up training history relative to today:

  - 18 months of FTP and weight history
  - ~13 weeks of rides with 1 Hz power and HR streams, laid out as a normal
    training week (two interval days, endurance, a long ride) with every
    fourth week easier, plus the odd ride with no power meter
  - progression scores, an adopted plan, completed workouts on the calendar
    for the last four weeks and planned ones for the next four

The rides are generated from interval targets, so the power curve, FTP
estimate and fatigue chart behave the way they would for a real athlete.
Load numbers go through the same ``engine`` functions the Strava sync uses.

The random seed is fixed: every reset produces the same athlete.
"""

import datetime
import random
from dataclasses import dataclass

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import FTPHistory, WeightHistory
from apps.integrations.models import Activity, DataSource, EffortSource
from apps.plans.models import TrainingPlan, UserPlan, UserProgressionScores, WorkoutBlock
from apps.scheduler.models import ScheduledWorkout
from engine.hr import compute_hr_tss_from_stream
from engine.tss import compute_power_tss, normalized_power

from . import conf

HISTORY_DAYS = 90
CALENDAR_WEEKS_BACK = 4
CALENDAR_WEEKS_AHEAD = 4
PLAN_SLUG = "sustainable-training"

MAX_HR = 185
RESTING_HR = 52

# (days ago, FTP watts, source)
FTP_HISTORY = [(540, 218, "ramp_test"), (270, 237, "20min_test"), (60, 251, "ramp_test")]
# (days ago, kg)
WEIGHT_HISTORY = [(540, 76.2), (270, 74.8), (60, 73.5), (7, 73.1)]

PROGRESSION_SCORES = {
    "recovery": 5.0,
    "endurance": 6.5,
    "tempo": 5.0,
    "sweet_spot": 5.5,
    "threshold": 4.0,
    "vo2max": 3.5,
    "anaerobic": 3.0,
}

# ── Ride templates ─────────────────────────────────────────────────────────────
#
# A ride is a list of segments: (seconds, start fraction of FTP, end fraction).

Segment = tuple[int, float, float]

WARMUP: list[Segment] = [(600, 0.45, 0.72)]
COOLDOWN: list[Segment] = [(480, 0.60, 0.40)]


def _intervals(reps: int, work_s: int, work: float, rest_s: int, rest: float = 0.5):
    out: list[Segment] = []
    for i in range(reps):
        out.append((work_s, work, work))
        if i < reps - 1:
            out.append((rest_s, rest, rest))
    return out


@dataclass(frozen=True)
class RideKind:
    key: str
    name: str
    category: str | None  # WorkoutBlock category this ride would be scheduled as
    effort: int  # typical RPE
    has_power: bool = True
    surges: bool = False  # outdoor group ride: random hard efforts

    def segments(self, rng: random.Random, scale: float = 1.0) -> list[Segment]:
        m = 60
        if self.key == "endurance":
            return [(5 * m, 0.50, 0.66), (int(rng.randint(95, 125) * m * scale), 0.67, 0.67)]
        if self.key == "long":
            return [(5 * m, 0.50, 0.64), (int(rng.randint(150, 185) * m * scale), 0.64, 0.64)]
        if self.key == "recovery":
            return [(int(rng.randint(35, 45) * m), 0.48, 0.48)]
        if self.key == "sweet_spot":
            work = rng.choice([12, 15]) * m
            return WARMUP + _intervals(3, work, 0.90, 5 * m) + [(12 * m, 0.62, 0.62)] + COOLDOWN
        if self.key == "threshold":
            work = rng.choice([16, 18, 20]) * m
            return WARMUP + _intervals(2, work, 0.98, 8 * m) + COOLDOWN
        if self.key == "vo2max":
            return WARMUP + _intervals(5, 4 * m, 1.12, 4 * m) + COOLDOWN
        if self.key == "group":
            return [(10 * m, 0.50, 0.68), (int(rng.randint(95, 115) * m), 0.68, 0.68)] + COOLDOWN
        if self.key == "tt":
            return WARMUP + [(60 * m, 0.96, 0.96)] + COOLDOWN
        if self.key == "hr_only":
            return [(int(rng.randint(70, 90) * m), 0.70, 0.70)]
        raise ValueError(self.key)


KINDS = {
    k.key: k
    for k in (
        RideKind("endurance", "Endurance", "endurance", 4),
        RideKind("long", "Long Ride", "endurance", 6),
        RideKind("recovery", "Recovery Spin", "recovery", 2),
        RideKind("sweet_spot", "Sweet Spot Intervals", "sweet_spot", 7),
        RideKind("threshold", "Threshold Blocks", "threshold", 8),
        RideKind("vo2max", "VO2 Max Efforts", "vo2max", 9),
        RideKind("group", "Group Ride", None, 8, surges=True),
        RideKind("tt", "Hour of Power", None, 9),
        RideKind("hr_only", "MTB (no power meter)", None, 6, has_power=False),
    )
}

# Interval days rotate through these, one pair per week: (Tuesday, Thursday).
QUALITY_ROTATION = [
    ("sweet_spot", "threshold"),
    ("threshold", "sweet_spot"),
    ("sweet_spot", "vo2max"),
    ("sweet_spot", None),  # every fourth week is easier
]


def week_plan(monday: datetime.date) -> dict[int, str]:
    """{weekday: ride kind} for the week starting *monday* (Mon=0 is a rest day)."""
    week_index = monday.toordinal() // 7
    tue, thu = QUALITY_ROTATION[week_index % 4]
    plan = {1: tue, 2: "endurance", 3: thu or "endurance", 5: "long"}
    plan[6] = "group" if week_index % 2 else "endurance"
    if week_index % 4 != 3:
        plan[4] = "recovery"
    if week_index % 3 == 0:
        plan[6] = "hr_only"
    if week_index % 4 == 1:
        plan[6] = "tt"  # one all-out hour a month keeps the FTP estimate honest
    return plan


def is_easy_week(monday: datetime.date) -> bool:
    return (monday.toordinal() // 7) % 4 == 3


# ── Stream synthesis ───────────────────────────────────────────────────────────


def synth_streams(
    rng: random.Random, kind: RideKind, ftp: int, scale: float = 1.0
) -> tuple[list[int], list[int]]:
    """Return 1 Hz (watts, heartrate) lists for one ride."""
    targets: list[float] = []
    for seconds, start, end in kind.segments(rng, scale):
        step = (end - start) / max(seconds - 1, 1)
        targets.extend(start + step * i for i in range(seconds))

    if kind.surges:
        t = 15 * 60
        while t < len(targets) - 10 * 60:
            length = rng.randint(15, 240)
            level = rng.uniform(1.0, 1.25) if length > 60 else rng.uniform(1.3, 1.9)
            targets[t : t + length] = [level] * length
            t += length + rng.randint(120, 600)

    watts: list[int] = []
    heartrate: list[int] = []
    wobble = 0.0
    hr = RESTING_HR + 35.0
    for i, frac in enumerate(targets):
        # Slowly wandering noise around the target, like a rider holding a number
        wobble = 0.9 * wobble + rng.gauss(0, 0.02)
        power = max(0.0, (frac + wobble) * ftp)
        watts.append(round(power))

        # HR chases a steady-state value for the current power, with drift
        steady = RESTING_HR + (MAX_HR - RESTING_HR) * min(1.0, 0.28 + 0.62 * power / ftp)
        steady += 6.0 * i / 7200  # cardiac drift
        hr += (steady - hr) / (25 if steady > hr else 45)
        heartrate.append(round(min(MAX_HR, hr + rng.gauss(0, 0.6))))

    return watts, heartrate


# ── Reset ──────────────────────────────────────────────────────────────────────


def _silent(_msg):
    pass


@transaction.atomic
def reset_demo(log=_silent):
    """Create the demo user if needed, wipe its data, and reseed it."""
    today = datetime.date.today()
    User = get_user_model()

    if not WorkoutBlock.objects.exists():
        call_command("seed_plans", verbosity=0)

    user, created = User.objects.get_or_create(username=conf.username())
    user.email = conf.email()
    user.first_name, user.last_name = "Demo", "Rider"
    user.max_hr, user.resting_hr = MAX_HR, RESTING_HR
    # Visitors can change the model settings; put the defaults back.
    user.ftp_method = ""
    user.ctl_days = User._meta.get_field("ctl_days").default
    user.atl_days = User._meta.get_field("atl_days").default
    user.is_active, user.is_staff, user.is_superuser = True, False, False
    # A shared login must never hold real Strava credentials
    user.strava_athlete_id = None
    user.strava_access_token = user.strava_refresh_token = None
    user.strava_token_expires_at = None
    # Only re-hash when needed: a new hash logs out everyone browsing the demo
    if not user.check_password(conf.password()):
        user.set_password(conf.password())
    user.save()
    log(f"{'Created' if created else 'Reset'} demo user: {user.username}")

    ScheduledWorkout.objects.filter(user=user).delete()
    Activity.objects.filter(user=user).delete()
    FTPHistory.objects.filter(user=user).delete()
    WeightHistory.objects.filter(user=user).delete()
    UserPlan.objects.filter(user=user).delete()

    for days_ago, ftp, source in FTP_HISTORY:
        user.record_ftp(
            ftp, effective_date=today - datetime.timedelta(days=days_ago), source=source
        )
    for days_ago, kg in WEIGHT_HISTORY:
        user.record_weight(kg, effective_date=today - datetime.timedelta(days=days_ago))

    scores, _ = UserProgressionScores.objects.get_or_create(user=user)
    for category, score in PROGRESSION_SCORES.items():
        scores.set_score(category, score)
    scores.save()

    activities = _seed_activities(user, today)
    log(f"Seeded {len(activities)} activities over the past {HISTORY_DAYS} days.")

    n_cal = _seed_calendar(user, today, activities)
    log(f"Seeded {n_cal} calendar entries.")

    plan = TrainingPlan.objects.filter(slug=PLAN_SLUG).first()
    if plan:
        monday = today - datetime.timedelta(days=today.weekday())
        UserPlan.objects.create(
            user=user, plan=plan, start_date=monday - datetime.timedelta(weeks=6), is_active=True
        )
    return user


def _monday(day: datetime.date) -> datetime.date:
    return day - datetime.timedelta(days=day.weekday())


def _seed_activities(user, today) -> dict[datetime.date, tuple[RideKind, Activity]]:
    rng = random.Random(42)
    ftp_by_date = sorted((today - datetime.timedelta(days=d), ftp) for d, ftp, _ in FTP_HISTORY)
    rows: list[tuple[datetime.date, RideKind, Activity]] = []

    for days_ago in range(HISTORY_DAYS, 0, -1):
        day = today - datetime.timedelta(days=days_ago)
        monday = _monday(day)
        key = week_plan(monday).get(day.weekday())
        if key is None:
            continue
        kind = KINDS[key]
        # Life happens: now and then a ride is missed (never the long one)
        if key not in ("long", "tt") and rng.random() < 0.08:
            continue

        ftp = [f for d, f in ftp_by_date if d <= day][-1]
        scale = 0.7 if is_easy_week(monday) else 1.0
        watts, heartrate = synth_streams(rng, kind, ftp, scale)
        seconds = len(watts)
        time_axis = list(range(seconds))
        avg_hr = round(sum(heartrate) / seconds)

        fields: dict = {}
        if kind.has_power:
            np = normalized_power(watts)
            power = compute_power_tss(np, ftp, seconds)
            fields = {
                "average_watts": round(sum(watts) / seconds),
                "normalized_power": np,
                "intensity_factor": power.intensity_factor,
                "tss": power.tss,
                "power_data": {"time": time_axis, "watts": watts},
            }
        else:
            hr_result = compute_hr_tss_from_stream(heartrate, max_hr=MAX_HR, resting_hr=RESTING_HR)
            fields = {"hr_tss": hr_result.hr_tss if hr_result else None}

        start = timezone.make_aware(
            datetime.datetime.combine(day, datetime.time(rng.randint(6, 9), rng.randint(0, 59)))
        )
        speed = rng.uniform(7.2, 8.6) if kind.has_power else rng.uniform(4.0, 5.0)  # m/s
        rows.append(
            (
                day,
                kind,
                Activity(
                    user=user,
                    source=DataSource.STRAVA,
                    external_id=f"demo-{user.pk}-{day.isoformat()}",
                    name=kind.name,
                    sport_type="Ride" if kind.has_power else "MountainBikeRide",
                    start_datetime=start,
                    duration_seconds=seconds,
                    distance_meters=round(seconds * speed),
                    elevation_gain_meters=round(seconds * rng.uniform(0.05, 0.18)),
                    average_hr=avg_hr,
                    max_hr=max(heartrate),
                    hr_data={"time": time_axis, "heartrate": heartrate},
                    perceived_effort=max(1, min(10, kind.effort + rng.choice([-1, 0, 0, 1]))),
                    effort_source=rng.choice(
                        [EffortSource.MANUAL, EffortSource.MANUAL, EffortSource.STRAVA]
                    ),
                    raw_data={"demo": True},
                    **fields,
                ),
            )
        )

    Activity.objects.bulk_create([a for _, _, a in rows])
    saved = {
        a.external_id: a for a in Activity.objects.filter(user=user).defer("power_data", "hr_data")
    }
    return {day: (kind, saved[a.external_id]) for day, kind, a in rows}


def _block_for(category: str, score: float) -> WorkoutBlock | None:
    """The workout the athlete's score maps to: highest rung at or below it."""
    blocks = WorkoutBlock.objects.filter(category=category)
    return (
        blocks.filter(progression_score__lte=score).order_by("-progression_score").first()
        or blocks.order_by("progression_score").first()
    )


def _seed_calendar(user, today, activities) -> int:
    """Completed workouts for recent weeks (linked to rides) and planned ones ahead."""
    entries: list[ScheduledWorkout] = []
    start = today - datetime.timedelta(weeks=CALENDAR_WEEKS_BACK)
    end = today + datetime.timedelta(weeks=CALENDAR_WEEKS_AHEAD)

    day = start
    while day <= end:
        if day < today:
            kind, activity = activities.get(day, (None, None))
        else:
            key = week_plan(_monday(day)).get(day.weekday())
            kind, activity = (KINDS[key] if key else None), None
            if day == today and today in activities:
                kind = None

        if kind is not None and kind.category:
            score = PROGRESSION_SCORES[kind.category] + (1.5 if kind.key == "long" else 0)
            block = _block_for(kind.category, score)
            if block:
                entries.append(
                    ScheduledWorkout(
                        user=user,
                        workout=block,
                        date=day,
                        completed=activity is not None,
                        activity=activity,
                    )
                )
        day += datetime.timedelta(days=1)

    ScheduledWorkout.objects.bulk_create(entries)
    return len(entries)
