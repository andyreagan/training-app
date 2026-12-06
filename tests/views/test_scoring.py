"""Activities record which load model scored them, and can be re-scored."""

import datetime

import pytest
from django.core.management import call_command
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.urls import reverse

from apps.integrations.models import Activity, DataSource
from apps.integrations.scoring import is_stale, rescore_user, score_activity
from apps.integrations.strava.sync import apply_streams, upsert_activity
from engine import load as load_engine

RAW = {
    "id": 999,
    "name": "Ride",
    "start_date": "2026-02-15T10:00:00Z",
    "moving_time": 3600,
    "average_watts": 180,
    "weighted_average_watts": 200,
    "sport_type": "Ride",
    "average_heartrate": 150,
    "max_heartrate": 175,
}


@pytest.fixture
def rider(user):
    user.max_hr, user.resting_hr = 185, 60
    user.save()
    user.record_ftp(200, effective_date=datetime.date(2026, 1, 1))
    return user


@pytest.mark.django_db
class TestSyncStampsTheModel:
    def test_power_ride(self, rider):
        act = upsert_activity(rider, RAW)
        assert (act.load, act.load_model, act.load_model_version) == (100.0, "power_np", 1)
        assert act.intensity_factor == 1.0
        assert act.load_scored_at is not None

    def test_ride_without_power_uses_hr_model(self, rider):
        raw = {k: v for k, v in RAW.items() if "watts" not in k}
        act = upsert_activity(rider, raw)
        assert act.load_model == "hr_trimp"
        assert act.load > 0
        assert act.intensity_factor is None

    def test_hr_stream_improves_the_hr_score(self, rider):
        raw = {k: v for k, v in RAW.items() if "watts" not in k}
        act = upsert_activity(rider, raw)
        from_average = act.load
        uneven = [120] * 1800 + [180] * 1800
        streams = {"time": {"data": list(range(3600))}, "heartrate": {"data": uneven}}
        changed = apply_streams(act, rider, streams)
        assert "load" in changed
        assert act.load > from_average
        assert act.load_model == "hr_trimp"

    def test_unscorable_ride_has_no_load_and_no_model(self, django_user_model):
        bare = django_user_model.objects.create(username="bare")  # no FTP, no max HR
        act = upsert_activity(bare, RAW)
        assert (act.load, act.load_model, act.load_model_version) == (None, "", None)

    def test_resync_does_not_restamp_an_unchanged_score(self, rider):
        first = upsert_activity(rider, RAW).load_scored_at
        assert upsert_activity(rider, RAW).load_scored_at == first


@pytest.mark.django_db
class TestRescoring:
    def test_ftp_history_change_rescores(self, auth_client, rider):
        act = upsert_activity(rider, RAW)
        assert act.load == 100.0
        resp = auth_client.post(
            reverse("ftp_history"),
            {"add_ftp": "1", "ftp": 250, "effective_date": "2026-02-01", "source": "manual"},
        )
        assert resp.status_code == 302
        act.refresh_from_db()
        assert act.intensity_factor == 0.8
        assert act.load == 64.0

    def test_choosing_a_model_rescores(self, auth_client, rider):
        act = upsert_activity(rider, RAW)
        resp = auth_client.post(
            reverse("profile"),
            {
                "save_models": "1",
                "load_model": "hr_trimp",
                "ftp_method": "",
                "ctl_days": 42,
                "atl_days": 7,
            },
        )
        assert resp.status_code == 302
        act.refresh_from_db()
        assert act.load_model == "hr_trimp"
        assert act.intensity_factor is None

    def test_chosen_model_that_cannot_score_leaves_no_load(self, rider):
        raw = {k: v for k, v in RAW.items() if "watts" not in k}
        rider.load_model = "power_np"
        rider.save()
        act = upsert_activity(rider, raw)
        assert act.load is None

    def test_max_hr_change_rescores(self, auth_client, rider):
        raw = {k: v for k, v in RAW.items() if "watts" not in k}
        act = upsert_activity(rider, raw)
        before = act.load
        auth_client.post(
            reverse("profile"),
            {"save_profile": "1", "max_hr": 195, "resting_hr": 60, "email": "", "weight_kg": ""},
        )
        act.refresh_from_db()
        assert act.load < before  # same HR is a smaller share of a bigger reserve

    def test_hand_entered_load_is_never_touched(self, rider):
        act = Activity.objects.create(
            user=rider,
            source=DataSource.MANUAL,
            external_id="hand",
            name="Typed in",
            sport_type="Ride",
            start_datetime=datetime.datetime(2026, 2, 1, tzinfo=datetime.UTC),
            duration_seconds=3600,
            normalized_power=200,
            load=55,
        )
        assert score_activity(act) == []
        assert rescore_user(rider) == 0
        act.refresh_from_db()
        assert (act.load, act.load_model) == (55, "")

    def test_stale_only_picks_up_an_improved_model(self, rider, monkeypatch):
        act = upsert_activity(rider, RAW)
        assert not is_stale(act)
        assert rescore_user(rider, only_stale=True) == 0

        def better(ride, athlete):
            return load_engine.LoadScore(123.0, "power_np", 2, intensity_factor=1.0)

        v2 = load_engine.LoadModel("power_np", 2, "improved", "power", better)
        monkeypatch.setattr(load_engine, "MODELS", [v2, load_engine.MODELS[1]])

        assert is_stale(act)
        call_command("rescore", "--stale")
        act.refresh_from_db()
        assert (act.load, act.load_model_version) == (123.0, 2)
        assert not is_stale(act)

    def test_command_rejects_unknown_user(self, db):
        from django.core.management.base import CommandError

        with pytest.raises(CommandError):
            call_command("rescore", "--user", "nobody")


@pytest.mark.django_db
def test_activity_page_says_which_model(auth_client, rider):
    act = upsert_activity(rider, RAW)
    html = auth_client.get(reverse("activity_detail", args=[act.pk])).content.decode()
    assert "TSS from normalized power and FTP" in html


@pytest.mark.django_db(transaction=True)
def test_migration_carries_tss_into_load():
    before = [("integrations", "0003_hr_data_and_hr_tss"), ("accounts", "0004_model_settings")]
    executor = MigrationExecutor(connection)
    executor.migrate(before)
    old = executor.loader.project_state(before).apps
    user = old.get_model("accounts", "User").objects.create(username="old-rider")
    OldActivity = old.get_model("integrations", "Activity")

    def make(ext, **kw):
        return OldActivity.objects.create(
            user=user,
            source="strava",
            external_id=ext,
            name=ext,
            sport_type="Ride",
            start_datetime=datetime.datetime(2026, 3, 1, tzinfo=datetime.UTC),
            duration_seconds=3600,
            **kw,
        )

    power = make("power", tss=88.5, intensity_factor=0.9)
    hr = make("hr", hr_tss=61.2)
    both = make("both", tss=70.0, hr_tss=65.0)
    neither = make("neither")

    executor = MigrationExecutor(connection)
    executor.migrate(executor.loader.graph.leaf_nodes())

    def now(pk):
        a = Activity.objects.get(pk=pk)
        return a.load, a.load_model, a.load_model_version, a.load_scored_at is not None

    assert now(power.pk) == (88.5, "power_np", 1, True)
    assert now(hr.pk) == (61.2, "hr_trimp", 1, True)
    assert now(both.pk) == (70.0, "power_np", 1, True)
    assert now(neither.pk) == (None, "", None, False)
    assert Activity.objects.get(pk=power.pk).intensity_factor == 0.9
