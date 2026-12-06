"""
Tests for demo mode:
  - /demo/ auto-login view
  - DemoModeMiddleware (banner flag; Strava views blocked)
  - setup_demo management command
"""

import pytest
from django.contrib.auth import get_user_model
from django.test import Client

User = get_user_model()

DEMO_USERNAME = "demo"
DEMO_PASSWORD = "demo1234"


# ── fixtures ───────────────────────────────────────────────────────────────────


@pytest.fixture
def demo_user(db):
    """Create a minimal demo user (no seeded data — unit tests don't need it)."""
    u = User.objects.create_user(
        username=DEMO_USERNAME,
        password=DEMO_PASSWORD,
        email="demo@example.com",
        max_hr=185,
        resting_hr=52,
    )
    import datetime

    u.record_ftp(250, effective_date=datetime.date(2025, 1, 1))
    return u


@pytest.fixture
def demo_client(demo_user):
    c = Client()
    c.login(username=DEMO_USERNAME, password=DEMO_PASSWORD)
    return c


# ── /demo/ auto-login view ─────────────────────────────────────────────────────


class TestDemoLoginView:
    def test_redirects_to_dashboard(self, demo_user, client):
        resp = client.get("/demo/")
        assert resp.status_code == 302
        assert resp["Location"] in ("/dashboard/", "http://testserver/dashboard/")

    def test_logs_in_demo_user(self, demo_user, client):
        client.get("/demo/")
        resp = client.get("/dashboard/")
        assert resp.status_code == 200

    def test_already_demo_redirects(self, demo_client):
        resp = demo_client.get("/demo/")
        assert resp.status_code == 302

    def test_missing_demo_user_shows_error(self, db, client):
        """If demo user doesn't exist, /demo/ should show an error and redirect."""
        resp = client.get("/demo/")
        assert resp.status_code == 302
        assert "login" in resp["Location"]

    def test_logs_out_existing_session_first(self, demo_user, user, client):
        """A real user visiting /demo/ should be swapped to demo session."""
        client.force_login(user)
        resp = client.get("/demo/")
        assert resp.status_code == 302
        # Should now be the demo user
        client.get("/dashboard/")
        session_user = client.session.get("_auth_user_id")
        assert str(demo_user.pk) == session_user


# ── DemoModeMiddleware ─────────────────────────────────────────────────────────


class TestDemoModeMiddleware:
    def test_is_demo_true_for_demo_user(self, demo_client):
        """request.is_demo should be True — banner should appear."""
        resp = demo_client.get("/dashboard/")
        assert resp.status_code == 200
        assert b"demo-banner" in resp.content

    def test_is_demo_false_for_real_user(self, client, user):
        client.force_login(user)
        resp = client.get("/dashboard/")
        assert b"demo-banner" not in resp.content

    def test_is_demo_false_for_anonymous(self, client):
        resp = client.get("/accounts/login/")
        assert b"demo-banner" not in resp.content

    def test_demo_user_can_post(self, demo_client):
        """Demo users are NOT blocked — they can make changes freely."""
        resp = demo_client.post("/accounts/profile/", data={"save_profile": "1"})
        # Profile form submission should process normally (redirect on success/invalid)
        assert resp.status_code in (200, 302)

    def test_demo_user_can_get(self, demo_client):
        resp = demo_client.get("/dashboard/")
        assert resp.status_code == 200

    def test_login_works_for_demo(self, demo_user, client):
        resp = client.post(
            "/accounts/login/",
            data={"username": DEMO_USERNAME, "password": DEMO_PASSWORD},
        )
        assert resp.status_code == 302

    def test_logout_works_for_demo(self, demo_client):
        resp = demo_client.post("/accounts/logout/")
        assert resp.status_code == 302


# ── setup_demo management command ─────────────────────────────────────────────


class TestSetupDemoCommand:
    def test_creates_demo_user(self, db):
        from django.core.management import call_command

        # Need at least some workout blocks for schedule seeding
        # (progressions command not run here — just check user creation)
        call_command("setup_demo", "--quiet")

        u = User.objects.get(username=DEMO_USERNAME)
        assert u.check_password(DEMO_PASSWORD)
        assert u.max_hr == 185
        assert u.resting_hr == 52

    def test_seeds_ftp_history(self, db):
        from django.core.management import call_command

        call_command("setup_demo", "--quiet")

        u = User.objects.get(username=DEMO_USERNAME)
        assert u.ftp_history.count() == 3
        assert u.ftp == 251

    def test_seeds_weight_history(self, db):
        from django.core.management import call_command

        call_command("setup_demo", "--quiet")

        u = User.objects.get(username=DEMO_USERNAME)
        assert u.weight_history.count() == 4

    def test_seeds_activities(self, db):
        from django.core.management import call_command

        from apps.integrations.models import Activity

        call_command("setup_demo", "--quiet")

        u = User.objects.get(username=DEMO_USERNAME)
        count = Activity.objects.filter(user=u).count()
        assert count > 20  # should be ~30–45

    def test_activities_have_power_and_hr_streams(self, db):
        from django.core.management import call_command

        from apps.integrations.models import Activity

        call_command("setup_demo", "--quiet")

        u = User.objects.get(username=DEMO_USERNAME)
        acts = Activity.objects.filter(user=u, power_data__isnull=False)
        assert acts.count() > 20
        act = acts.first()
        assert "watts" in act.power_data
        assert "heartrate" in act.hr_data

    def test_activities_have_tss(self, db):
        from django.core.management import call_command

        from apps.integrations.models import Activity

        call_command("setup_demo", "--quiet")

        u = User.objects.get(username=DEMO_USERNAME)
        # Every ride carries a load number: power TSS, or HR TSS without a power meter
        assert not Activity.objects.filter(user=u, load__isnull=True).exists()
        assert Activity.objects.filter(user=u, load_model="power_np").count() > 20
        assert Activity.objects.filter(user=u, load_model="hr_trimp", load__gt=0).exists()
        # ...and says which model scored it, at which version, and when
        assert not Activity.objects.filter(user=u, load_model_version__isnull=True).exists()
        assert not Activity.objects.filter(user=u, load_scored_at__isnull=True).exists()

    def test_idempotent(self, db):
        """Running setup_demo twice should not duplicate data."""
        from django.core.management import call_command

        from apps.integrations.models import Activity

        call_command("setup_demo", "--quiet")
        first_count = Activity.objects.filter(user=User.objects.get(username=DEMO_USERNAME)).count()

        call_command("setup_demo", "--quiet")
        second_count = Activity.objects.filter(
            user=User.objects.get(username=DEMO_USERNAME)
        ).count()

        assert first_count == second_count

    def test_seeds_progression_scores(self, db):
        from django.core.management import call_command

        from apps.plans.models import UserProgressionScores

        call_command("setup_demo", "--quiet")

        u = User.objects.get(username=DEMO_USERNAME)
        scores, _ = UserProgressionScores.objects.get_or_create(user=u)
        assert scores.score_for("endurance") == 6.5
        assert scores.score_for("threshold") == 4.0

    def test_sweet_spot_score_is_set(self, db):
        from django.core.management import call_command

        call_command("setup_demo", "--quiet")
        u = User.objects.get(username=DEMO_USERNAME)
        assert u.progression_scores.score_for("sweet_spot") == 5.5

    def test_seeds_calendar_past_and_future(self, db):
        import datetime

        from django.core.management import call_command

        from apps.scheduler.models import ScheduledWorkout

        call_command("setup_demo", "--quiet")
        u = User.objects.get(username=DEMO_USERNAME)
        today = datetime.date.today()
        done = ScheduledWorkout.objects.filter(user=u, date__lt=today)
        ahead = ScheduledWorkout.objects.filter(user=u, date__gt=today)
        assert done.count() >= 8
        assert not done.filter(activity__isnull=True).exists()
        assert not done.filter(completed=False).exists()
        assert ahead.count() >= 12
        assert ahead.filter(workout__category="sweet_spot").exists()
        assert not ahead.filter(completed=True).exists()

    def test_adopts_plan(self, db):
        from django.core.management import call_command

        call_command("setup_demo", "--quiet")
        u = User.objects.get(username=DEMO_USERNAME)
        assert u.user_plans.filter(is_active=True).count() == 1

    def test_reset_keeps_sessions_alive(self, db, client):
        """A reset must not change the password hash (that would log visitors out)."""
        from django.core.management import call_command

        call_command("setup_demo", "--quiet")
        client.get("/demo/")
        call_command("setup_demo", "--quiet")
        assert client.get("/dashboard/").status_code == 200

    def test_reset_clears_strava_tokens_and_edits(self, db):
        from django.core.management import call_command

        call_command("setup_demo", "--quiet")
        u = User.objects.get(username=DEMO_USERNAME)
        u.strava_athlete_id = 12345
        u.strava_refresh_token = "someone-elses-token"
        u.first_name = "Vandal"
        u.save()
        u.record_ftp(999)

        call_command("setup_demo", "--quiet")
        u.refresh_from_db()
        assert not u.strava_connected
        assert u.strava_refresh_token is None
        assert u.first_name == "Demo"
        assert u.ftp == 251

    def test_demo_pages_render(self, db, client):
        """Every main page works for the seeded demo user."""
        from django.core.management import call_command

        from apps.integrations.models import Activity

        call_command("setup_demo", "--quiet")
        client.get("/demo/")
        act = Activity.objects.filter(user__username=DEMO_USERNAME, power_data__isnull=False)[0]
        hr_only = Activity.objects.filter(user__username=DEMO_USERNAME, power_data__isnull=True)[0]
        for url in [
            "/dashboard/",
            "/scheduler/",
            "/scheduler/api/events/?start=2020-01-01&end=2100-01-01",
            "/plans/",
            "/fatigue/",
            "/fatigue/api/data/",
            "/fatigue/api/power-profile/?days=30",
            "/integrations/",
            f"/integrations/activity/{act.pk}/",
            f"/integrations/activity/{act.pk}/api/power/",
            f"/integrations/activity/{hr_only.pk}/",
            "/accounts/profile/",
            "/accounts/ftp/",
            "/about/",
        ]:
            assert client.get(url).status_code == 200, url


# ── Guard rails for a shared public account ───────────────────────────────────


class TestDemoGuards:
    @pytest.mark.parametrize("url", ["/integrations/strava/connect/", "/integrations/strava/sync/"])
    def test_strava_is_blocked_for_demo(self, demo_client, url):
        resp = demo_client.get(url)
        assert resp.status_code == 302
        assert resp["Location"] == "/integrations/"

    def test_strava_callback_cannot_store_tokens(self, demo_client, demo_user):
        resp = demo_client.get("/integrations/strava/callback/?code=abc")
        assert resp.status_code == 302
        demo_user.refresh_from_db()
        assert not demo_user.strava_connected

    def test_strava_not_blocked_for_real_user(self, client, user):
        client.force_login(user)
        resp = client.get("/integrations/strava/connect/")
        assert resp.status_code == 302
        assert "/oauth/authorize" in resp["Location"]

    def test_demo_login_refuses_staff_account(self, db, client):
        """If someone names an admin 'demo', /demo/ must not hand it out."""
        User.objects.create_superuser(username=DEMO_USERNAME, password="x")
        resp = client.get("/demo/")
        assert "login" in resp["Location"]
        assert "_auth_user_id" not in client.session

    def test_demo_disabled(self, demo_user, client, settings):
        settings.DEMO_ENABLED = False
        assert client.get("/demo/").status_code == 404
        assert b"Open live demo" not in client.get("/accounts/login/").content
