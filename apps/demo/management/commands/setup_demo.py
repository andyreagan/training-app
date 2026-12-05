"""
management command: setup_demo

Creates (or resets) the demo user and its training data.  Safe to run
repeatedly: it wipes what the demo user owns, then rebuilds it.

    python manage.py setup_demo            # once
    python manage.py setup_demo --loop     # now, then on every reset boundary

``--loop`` is what the ``demo-reset`` service in docker-compose.yml runs.
The interval is ``DEMO_RESET_SECONDS`` (default 3600, i.e. on the hour).
"""

import time

from django.core.management.base import BaseCommand
from django.db import close_old_connections

from apps.demo import conf
from apps.demo.seed import reset_demo

RETRY_SECONDS = 30


class Command(BaseCommand):
    help = "Create or reset the demo user with seeded training data."

    def add_arguments(self, parser):
        parser.add_argument("--quiet", action="store_true", help="Suppress output.")
        parser.add_argument(
            "--loop",
            action="store_true",
            help="Keep running: reset now, then again at every reset boundary.",
        )

    def handle(self, *args, **options):
        def log(msg):
            if not options["quiet"]:
                self.stdout.write(msg)

        if not options["loop"]:
            reset_demo(log)
            log(self.style.SUCCESS("Demo data seeded successfully."))
            return

        while True:
            try:
                close_old_connections()
                reset_demo(log)
            except Exception as exc:
                # Database not up or not migrated yet: try again shortly
                self.stderr.write(time.strftime("%F %T") + f" demo reset failed: {exc!r}")
                self.stderr.flush()
                time.sleep(RETRY_SECONDS)
                continue
            self.stdout.write(time.strftime("%F %T") + " demo reset ok")
            self.stdout.flush()
            time.sleep(conf.seconds_until_reset() + 1)
