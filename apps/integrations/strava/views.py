"""Strava OAuth + sync views.  The ingestion itself lives in ``sync.py``."""

import datetime

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect

from .client import exchange_code, get_oauth_url
from .sync import sync_user


@login_required
def strava_connect(request):
    url = get_oauth_url(
        redirect_uri=settings.STRAVA_REDIRECT_URI,
        client_id=settings.STRAVA_CLIENT_ID,
    )
    return redirect(url)


@login_required
def strava_callback(request):
    code = request.GET.get("code")
    error = request.GET.get("error")

    if error or not code:
        messages.error(request, f"Strava authorization failed: {error or 'no code'}")
        return redirect("integrations_home")

    try:
        data = exchange_code(
            code=code,
            client_id=settings.STRAVA_CLIENT_ID,
            client_secret=settings.STRAVA_CLIENT_SECRET,
            redirect_uri=settings.STRAVA_REDIRECT_URI,
        )
    except Exception as e:
        messages.error(request, f"Strava token exchange failed: {e}")
        return redirect("integrations_home")

    athlete = data.get("athlete", {})
    request.user.strava_athlete_id = athlete.get("id")
    request.user.strava_access_token = data["access_token"]
    request.user.strava_refresh_token = data["refresh_token"]
    request.user.strava_token_expires_at = datetime.datetime.fromtimestamp(
        data["expires_at"], tz=datetime.UTC
    )
    request.user.save(
        update_fields=[
            "strava_athlete_id",
            "strava_access_token",
            "strava_refresh_token",
            "strava_token_expires_at",
        ]
    )
    messages.success(
        request,
        f"Connected to Strava as {athlete.get('firstname', '')} {athlete.get('lastname', '')}.",
    )
    return redirect("integrations_home")


@login_required
def strava_disconnect(request):
    if request.method == "POST":
        request.user.strava_athlete_id = None
        request.user.strava_access_token = None
        request.user.strava_refresh_token = None
        request.user.strava_token_expires_at = None
        request.user.save(
            update_fields=[
                "strava_athlete_id",
                "strava_access_token",
                "strava_refresh_token",
                "strava_token_expires_at",
            ]
        )
        messages.info(request, "Disconnected from Strava.")
    return redirect("integrations_home")


@login_required
def strava_sync(request):
    """Pull recent Strava activities and upsert into Activity table."""
    if not request.user.strava_connected:
        messages.error(request, "Connect Strava first.")
        return redirect("integrations_home")

    try:
        synced = sync_user(request.user)
    except Exception as e:
        messages.error(request, f"Strava sync failed: {e}")
        return redirect("integrations_home")

    messages.success(request, f"Synced {synced} activities from Strava.")
    return redirect("integrations_home")
