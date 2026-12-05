from django.contrib import messages
from django.contrib.auth import get_user_model, login, logout
from django.http import Http404
from django.shortcuts import redirect

from . import conf


def demo_login_view(request):
    """Log the visitor in as the demo user and send them to the dashboard."""
    if not conf.enabled():
        raise Http404("Demo mode is disabled")

    if conf.is_demo_user(request.user):
        return redirect("dashboard")

    # Swap out any existing session
    if request.user.is_authenticated:
        logout(request)

    user = get_user_model().objects.filter(username=conf.username(), is_active=True).first()
    if user is None or user.is_staff or user.is_superuser:
        messages.error(
            request,
            "Demo account is not available right now. Please try again in a moment.",
        )
        return redirect("login")

    login(request, user, backend="django.contrib.auth.backends.ModelBackend")
    return redirect("dashboard")
