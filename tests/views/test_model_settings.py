"""Per-rider model settings: FTP method and fitness/fatigue time constants."""

import datetime
import json

import pytest
from django.urls import reverse

from apps.integrations.models import Activity, DataSource
from engine.ftp import METHODS


def _ride(user, days_ago=1, tss=100.0, watts=None):
    start = datetime.datetime.now(datetime.UTC) - datetime.timedelta(days=days_ago)
    return Activity.objects.create(
        user=user,
        source=DataSource.MANUAL,
        external_id=f"ms-{days_ago}",
        name="Ride",
        start_datetime=start,
        duration_seconds=len(watts) if watts else 3600,
        load=tss,
        power_data={"time": list(range(len(watts))), "watts": watts} if watts else None,
    )


def _post(auth_client, **overrides):
    data = {"save_models": "1", "ftp_method": "", "ctl_days": 42, "atl_days": 7, **overrides}
    return auth_client.post(reverse("profile"), data)


@pytest.mark.django_db
class TestModelSettingsForm:
    def test_defaults_are_the_engine_defaults(self, user):
        assert (user.ftp_method, user.ctl_days, user.atl_days) == ("", 42, 7)

    def test_profile_offers_every_ftp_method(self, auth_client):
        html = auth_client.get(reverse("profile")).content.decode()
        for method in METHODS:
            assert f'value="{method.name}"' in html

    def test_saves(self, auth_client, user):
        resp = _post(auth_client, ftp_method="20min_95pct", ctl_days=50, atl_days=5)
        assert resp.status_code == 302
        user.refresh_from_db()
        assert (user.ftp_method, user.ctl_days, user.atl_days) == ("20min_95pct", 50, 5)

    @pytest.mark.parametrize(
        "bad",
        [
            {"ftp_method": "nope"},
            {"ctl_days": 5},
            {"ctl_days": 400},
            {"atl_days": 1},
            {"atl_days": 30},
        ],
    )
    def test_rejects_bad_values(self, auth_client, user, bad):
        resp = _post(auth_client, **bad)
        assert resp.status_code == 200  # re-rendered with errors
        user.refresh_from_db()
        assert (user.ftp_method, user.ctl_days, user.atl_days) == ("", 42, 7)


@pytest.mark.django_db
class TestSettingsAreUsed:
    def _today_metrics(self, auth_client):
        resp = auth_client.get(reverse("fatigue_data_api"), {"days_back": 3, "days_forward": 0})
        return json.loads(resp.content)[-1]

    def test_time_constants_change_fitness_and_fatigue(self, auth_client, user):
        _ride(user, days_ago=0, tss=100.0)
        default = self._today_metrics(auth_client)
        assert default["ctl"] == pytest.approx(100 / 42, abs=0.06)
        assert default["atl"] == pytest.approx(100 / 7, abs=0.06)

        user.ctl_days, user.atl_days = 21, 14
        user.save()
        changed = self._today_metrics(auth_client)
        assert changed["ctl"] == pytest.approx(100 / 21, abs=0.06)
        assert changed["atl"] == pytest.approx(100 / 14, abs=0.06)

    def test_ftp_method_changes_power_profile_estimate(self, auth_client, user):
        # 20 min at 300 W inside an otherwise easy 70-minute ride:
        # 20-minute method → 285, 60-minute method → lower.
        watts = [150] * 1500 + [300] * 1200 + [150] * 1500
        _ride(user, days_ago=1, watts=watts)
        url = reverse("power_profile_api")

        lowest = json.loads(auth_client.get(url).content)["ftp_estimate"]
        assert lowest["method"] == "60min_best"

        user.ftp_method = "20min_95pct"
        user.save()
        chosen = json.loads(auth_client.get(url).content)["ftp_estimate"]
        assert chosen["method"] == "20min_95pct"
        assert chosen["ftp"] == 285
        assert chosen["ftp"] > lowest["ftp"]

    def test_ftp_method_changes_activity_page_estimate(self, auth_client, user):
        watts = [150] * 1500 + [300] * 1200 + [150] * 1500
        ride = _ride(user, days_ago=1, watts=watts)
        user.ftp_method = "20min_95pct"
        user.save()
        resp = auth_client.get(reverse("activity_detail", args=[ride.pk]))
        assert resp.context["ftp_estimate"].ftp == 285


@pytest.mark.django_db
def test_demo_reset_restores_model_settings(settings):
    from apps.demo.seed import reset_demo

    settings.DEMO_ENABLED = True
    user = reset_demo()
    user.ftp_method, user.ctl_days, user.atl_days = "20min_95pct", 30, 4
    user.save()
    user = reset_demo()
    assert (user.ftp_method, user.ctl_days, user.atl_days) == ("", 42, 7)
