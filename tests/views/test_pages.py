"""Tests for the public pages: landing redirect and About."""

import pytest


@pytest.mark.django_db
class TestHome:
    def test_anonymous_lands_on_about(self, client):
        resp = client.get("/")
        assert resp.status_code == 302
        assert resp["Location"] == "/about/"

    def test_signed_in_lands_on_dashboard(self, auth_client):
        resp = auth_client.get("/")
        assert resp["Location"] == "/dashboard/"


@pytest.mark.django_db
class TestAbout:
    def test_public(self, client):
        assert client.get("/about/").status_code == 200

    def test_links_to_source_and_demo(self, client, settings):
        html = client.get("/about/").content.decode()
        assert settings.SOURCE_URL in html
        assert "https://github.com/andyreagan/training-app" in html
        assert 'href="/demo/"' in html

    def test_lists_every_zone_and_export_format(self, client, seeded_plans):
        from apps.plans.models import WorkoutCategory
        from engine.exports import FORMATS

        html = client.get("/about/").content.decode()
        for category in WorkoutCategory:
            assert category.label in html
        for fmt in FORMATS.values():
            assert fmt.extension in html

    def test_names_every_model(self, client):
        from django.apps import apps

        html = client.get("/about/").content.decode()
        for label in ("accounts", "plans", "scheduler", "integrations"):
            for model in apps.get_app_config(label).get_models():
                assert model.__name__ in html, model.__name__

    def test_renders_for_signed_in_user(self, auth_client):
        assert auth_client.get("/about/").status_code == 200

    def test_footer_source_link_on_every_page(self, client, settings):
        assert settings.SOURCE_URL.encode() in client.get("/accounts/login/").content
