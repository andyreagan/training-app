"""
Site-level pages: the landing redirect, the public About page, the
per-calculation pages under it, and the signed-in dashboard.

This app owns no models.  It is the composition layer: it may read from any
other app, and no other app imports from it.
"""

import datetime

from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.shortcuts import redirect, render

from apps.integrations.models import Activity
from apps.plans.models import (
    CATEGORY_COLORS,
    TrainingPlan,
    UserProgressionScores,
    WorkoutBlock,
    WorkoutCategory,
)
from apps.scheduler.models import ScheduledWorkout
from engine.banister import TSB_ZONES
from engine.difficulty import DIFFICULTY_LABELS
from engine.exports import FORMATS
from engine.progressions import LADDERS, ZONE_POWER

from .calculations import BY_SLUG, CALCULATIONS


def home(request):
    """Signed-in athletes go to their dashboard; everyone else to About."""
    return redirect("dashboard" if request.user.is_authenticated else "about")


def about(request):
    """Public description of the app.  The tables are built from the code."""
    zones = []
    for category in WorkoutCategory:
        ladder = LADDERS[category.value]
        low, high = ZONE_POWER[category.value]
        zones.append(
            {
                "label": category.label,
                "color": CATEGORY_COLORS[category],
                "power": f"{low}–{high}%",
                "rungs": len(ladder),
                "first": ladder[0].summary(),
                "last": ladder[-1].summary(),
            }
        )

    return render(
        request,
        "pages/about.html",
        {
            "zones": zones,
            "rung_count": sum(z["rungs"] for z in zones),
            "workout_count": WorkoutBlock.objects.count(),
            "plans": TrainingPlan.objects.filter(is_published=True),
            "export_formats": FORMATS.values(),
            "tsb_zones": TSB_ZONES,
            "difficulty_labels": DIFFICULTY_LABELS.values(),
            "calculations": CALCULATIONS,
        },
    )


def calculations(request):
    """Index of the per-calculation pages."""
    return render(request, "pages/calc/index.html", {"calculations": CALCULATIONS})


def calculation(request, slug):
    """One calculation explained, with a worked example run through the engine."""
    calc = BY_SLUG.get(slug)
    if calc is None:
        raise Http404
    context = {"calc": calc, "calculations": CALCULATIONS, **calc.context()}
    return render(request, calc.template, context)


@login_required
def dashboard_view(request):
    today = datetime.date.today()
    upcoming = (
        ScheduledWorkout.objects.filter(user=request.user, date__gte=today)
        .select_related("workout")
        .order_by("date")[:7]
    )
    recent_activities = Activity.objects.filter(user=request.user).order_by("-start_datetime")[:5]
    this_week_start = today - datetime.timedelta(days=today.weekday())
    this_week_workouts = ScheduledWorkout.objects.filter(
        user=request.user,
        date__gte=this_week_start,
        date__lte=this_week_start + datetime.timedelta(days=6),
    ).select_related("workout")

    scores_obj, _ = UserProgressionScores.objects.get_or_create(user=request.user)

    context = {
        "upcoming": upcoming,
        "recent_activities": recent_activities,
        "this_week_workouts": this_week_workouts,
        "today": today,
        "rung_summary": scores_obj.rung_summary(),
        "ftp": request.user.ftp,
    }
    return render(request, "pages/dashboard.html", context)
