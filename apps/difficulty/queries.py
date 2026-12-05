"""
Database glue for difficulty prediction.

The model itself is ``engine.difficulty.predict``; this file only gathers
its inputs (the athlete's progression scores and their TSB on the day).
"""

import datetime

from apps.fatigue.queries import tsb_for_date
from apps.plans.models import UserProgressionScores
from engine.difficulty import DifficultyPrediction, predict


def get_user_scores(user) -> dict[str, float]:
    """Return {category: score} for the user's progression scores."""
    scores_obj, _ = UserProgressionScores.objects.get_or_create(user=user)
    return scores_obj.as_dict()


def predict_workout_difficulty(workout, user_scores, tsb) -> DifficultyPrediction:
    """Predict difficulty for a workout given the athlete's scores and a TSB."""
    return predict(
        workout_score=workout.progression_score,
        user_score=user_scores.get(workout.category, 5.0),
        tsb=tsb,
        intended_effort=workout.intended_effort,
    )


def predict_for_user(user, workout, on_date: datetime.date | None = None) -> DifficultyPrediction:
    """Predict how *workout* will feel for *user* on *on_date* (default today)."""
    on_date = on_date or datetime.date.today()
    return predict_workout_difficulty(workout, get_user_scores(user), tsb_for_date(user, on_date))
