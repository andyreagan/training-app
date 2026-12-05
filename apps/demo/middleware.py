"""
Demo mode middleware.

Tags requests made by the demo account with ``request.is_demo`` (the banner
keys off this) and turns away the few views a shared public account must not
reach: connecting a real Strava account would store someone's tokens on a
login that everybody has.

Everything else is allowed.  The demo user can edit anything it owns; the
``setup_demo`` command puts it all back on a timer.
"""

from django.contrib import messages
from django.shortcuts import redirect

from . import conf

# URL names the demo account may not use.
BLOCKED_URL_NAMES = frozenset({"strava_connect", "strava_callback", "strava_sync"})


class DemoModeMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.is_demo = conf.is_demo_user(request.user)
        return self.get_response(request)

    def process_view(self, request, view_func, view_args, view_kwargs):
        if not getattr(request, "is_demo", False):
            return None
        match = request.resolver_match
        if match and match.url_name in BLOCKED_URL_NAMES:
            messages.info(
                request,
                "Strava is switched off for the shared demo account. "
                "Create your own account to connect it.",
            )
            return redirect("integrations_home")
        return None
