"""
Strava → Activity ingestion.

``sync_user`` is the whole pipeline: list recent activities, upsert each one
as an ``Activity`` row, then back-fill power/HR streams.  The views only
handle OAuth and messages.

A new data source (Garmin, a file upload, …) would get its own subpackage
next to this one with the same shape: a client, and a ``sync`` module that
writes ``Activity`` rows with ``source`` set to its ``DataSource`` value.
Load numbers come from ``engine.tss`` and ``engine.hr`` so every source is
scored the same way.
"""

import datetime

from apps.integrations.models import Activity, DataSource, EffortSource
from engine.hr import (
    DEFAULT_RESTING_HR,
    compute_hr_tss,
    compute_hr_tss_from_stream,
    estimate_effort_from_hr,
)
from engine.tss import compute_power_tss

from .client import StravaClient

PAGE_SIZE = 50
FIRST_SYNC_DAYS = 90
STREAMS_PER_SYNC = 20  # stay well inside Strava's rate limit


def sync_user(user, client: StravaClient | None = None) -> int:
    """
    Pull activities newer than the last one we have (or the last 90 days on
    first sync), then fetch missing streams.  Returns the number upserted.
    """
    client = client or StravaClient(user)
    last = (
        Activity.objects.filter(user=user, source=DataSource.STRAVA)
        .order_by("-start_datetime")
        .first()
    )
    after = (
        last.start_datetime
        if last
        else datetime.datetime.now(tz=datetime.UTC) - datetime.timedelta(days=FIRST_SYNC_DAYS)
    )

    synced = 0
    page = 1
    while True:
        activities = client.get_activities(after=after, per_page=PAGE_SIZE, page=page)
        if not activities:
            break
        for raw in activities:
            upsert_activity(user, raw)
            synced += 1
        if len(activities) < PAGE_SIZE:
            break
        page += 1

    sync_streams(user, client)
    return synced


def upsert_activity(user, raw: dict) -> Activity:
    """Create or update an Activity from a Strava activity summary dict."""
    start_dt = datetime.datetime.fromisoformat(raw["start_date"].replace("Z", "+00:00"))
    duration = raw.get("moving_time", 0)

    # Use the FTP that was effective on the activity date, not the current FTP
    ftp = user.ftp_on_date(start_dt.date())
    avg_watts = raw.get("average_watts")
    np = raw.get("weighted_average_watts") or avg_watts
    power = compute_power_tss(np, ftp, duration)

    # HR-based TSS fallback when no power data
    hr_tss = None
    if power is None and raw.get("average_heartrate") and user.max_hr:
        hr_result = compute_hr_tss(
            avg_hr=raw["average_heartrate"],
            max_hr=user.max_hr,
            duration_seconds=duration,
            resting_hr=user.resting_hr or DEFAULT_RESTING_HR,
        )
        if hr_result:
            hr_tss = hr_result.hr_tss

    # Take Strava's RPE unless the athlete has already rated the ride here
    effort_defaults = {}
    strava_rpe = raw.get("perceived_exertion")
    if strava_rpe is not None:
        existing = (
            Activity.objects.filter(source=DataSource.STRAVA, external_id=str(raw["id"]))
            .values_list("effort_source", flat=True)
            .first()
        )
        if existing != EffortSource.MANUAL:
            effort_defaults["perceived_effort"] = int(strava_rpe)
            effort_defaults["effort_source"] = EffortSource.STRAVA

    activity, _ = Activity.objects.update_or_create(
        source=DataSource.STRAVA,
        external_id=str(raw["id"]),
        defaults={
            "user": user,
            "name": raw.get("name", "Strava Activity"),
            "sport_type": raw.get("sport_type", raw.get("type", "Ride")),
            "start_datetime": start_dt,
            "duration_seconds": duration,
            "distance_meters": raw.get("distance"),
            "elevation_gain_meters": raw.get("total_elevation_gain"),
            "average_watts": avg_watts,
            "normalized_power": np,
            "intensity_factor": power.intensity_factor if power else None,
            "tss": power.tss if power else None,
            "average_hr": raw.get("average_heartrate"),
            "max_hr": raw.get("max_heartrate"),
            "hr_tss": hr_tss,
            "strava_kudos": raw.get("kudos_count"),
            "strava_url": f"https://www.strava.com/activities/{raw['id']}",
            "raw_data": raw,
            **effort_defaults,
        },
    )
    return activity


def sync_streams(user, client: StravaClient) -> None:
    """Fetch power and HR streams for recent activities that are missing them."""
    activities = Activity.objects.filter(
        user=user,
        source=DataSource.STRAVA,
        power_data__isnull=True,
    ).order_by("-start_datetime")[:STREAMS_PER_SYNC]

    for activity in activities:
        try:
            streams = client.get_activity_streams(int(activity.external_id))
        except Exception:
            continue  # stream fetch failures are non-fatal
        update_fields = apply_streams(activity, user, streams)
        if update_fields:
            activity.save(update_fields=update_fields)


def apply_streams(activity: Activity, user, streams: dict) -> list[str]:
    """
    Copy stream data onto *activity* and derive HR-based numbers from it.
    Returns the list of changed field names (does not save).
    """
    time_data = streams.get("time", {}).get("data", [])
    watts = streams.get("watts", {}).get("data", [])
    heartrate = streams.get("heartrate", {}).get("data", [])
    changed: list[str] = []

    if time_data and watts:
        activity.power_data = {"time": time_data, "watts": watts}
        changed.append("power_data")

    if time_data and heartrate:
        activity.hr_data = {"time": time_data, "heartrate": heartrate}
        changed.append("hr_data")

        if user.max_hr:
            resting_hr = user.resting_hr or DEFAULT_RESTING_HR

            # hrTSS only when there is no power-based TSS
            if activity.tss is None:
                result = compute_hr_tss_from_stream(
                    heartrate, max_hr=user.max_hr, resting_hr=resting_hr
                )
                if result:
                    activity.hr_tss = result.hr_tss
                    changed.append("hr_tss")

            # Estimate effort from HR if nobody has rated the ride
            if activity.perceived_effort is None:
                avg_hr = activity.average_hr or (sum(heartrate) / len(heartrate))
                estimate = estimate_effort_from_hr(
                    avg_hr=avg_hr, max_hr=user.max_hr, resting_hr=resting_hr
                )
                if estimate:
                    activity.perceived_effort = estimate.effort
                    activity.effort_source = EffortSource.HR_ESTIMATE
                    changed.extend(["perceived_effort", "effort_source"])

    return changed
