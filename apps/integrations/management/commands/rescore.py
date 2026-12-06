"""
Re-score stored activities with the current load models.

    manage.py rescore                 every rider, every activity
    manage.py rescore --stale         only scores from an outdated model version
    manage.py rescore --user NAME     one rider

Run with --stale after raising a model's ``version`` in ``engine/load.py``.
"""

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from apps.integrations.scoring import rescore_user


class Command(BaseCommand):
    help = "Re-score activities with the engine's load models."

    def add_arguments(self, parser):
        parser.add_argument("--user", help="username; default is every rider")
        parser.add_argument(
            "--stale", action="store_true", help="only scores from an old model version"
        )

    def handle(self, *args, user=None, stale=False, **options):
        users = get_user_model().objects.all()
        if user:
            users = users.filter(username=user)
            if not users.exists():
                raise CommandError(f"No such user: {user}")
        for rider in users:
            changed = rescore_user(rider, only_stale=stale)
            self.stdout.write(f"{rider.username}: {changed} re-scored")
