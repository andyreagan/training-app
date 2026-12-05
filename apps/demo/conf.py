"""Demo settings, read from Django settings in one place."""

import time

from django.conf import settings


def enabled() -> bool:
    return getattr(settings, "DEMO_ENABLED", True)


def username() -> str:
    return getattr(settings, "DEMO_USERNAME", "demo")


def password() -> str:
    return getattr(settings, "DEMO_PASSWORD", "demo1234")


def email() -> str:
    return getattr(settings, "DEMO_EMAIL", "demo@example.com")


def reset_seconds() -> int:
    return int(getattr(settings, "DEMO_RESET_SECONDS", 3600))


def seconds_until_reset(now: float | None = None) -> int:
    """Resets are aligned to the clock (top of the hour for the default 3600)."""
    interval = reset_seconds()
    now = time.time() if now is None else now
    return interval - int(now) % interval


def is_demo_user(user) -> bool:
    return bool(user.is_authenticated and user.get_username() == username())
