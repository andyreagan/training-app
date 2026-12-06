"""The per-calculation pages under /about/calculations/."""

from pathlib import Path

import pytest

from apps.pages.calculations import CALCULATIONS

ROOT = Path(__file__).resolve().parents[2]
SLUGS = [c.slug for c in CALCULATIONS]


@pytest.mark.django_db
class TestCalculationPages:
    def test_index_is_public_and_links_every_page(self, client):
        resp = client.get("/about/calculations/")
        assert resp.status_code == 200
        html = resp.content.decode()
        for slug in SLUGS:
            assert f'href="/about/calculations/{slug}/"' in html

    @pytest.mark.parametrize("slug", SLUGS)
    def test_page_is_public_and_links_its_source(self, client, settings, slug):
        resp = client.get(f"/about/calculations/{slug}/")
        assert resp.status_code == 200
        html = resp.content.decode()
        calc = next(c for c in CALCULATIONS if c.slug == slug)
        assert f"{settings.SOURCE_URL}/blob/main/{calc.module}" in html
        assert f"{settings.SOURCE_URL}/blob/main/{calc.tests}" in html

    def test_unknown_slug_is_404(self, client):
        assert client.get("/about/calculations/nope/").status_code == 404

    def test_about_links_every_page(self, client):
        html = client.get("/about/").content.decode()
        for slug in SLUGS:
            assert f'href="/about/calculations/{slug}/"' in html

    def test_ftp_page_lists_every_method(self, client):
        from engine.ftp import METHODS

        html = client.get("/about/calculations/ftp/").content.decode()
        for method in METHODS:
            assert method.name in html
            assert method.description in html

    def test_ladder_page_lists_every_rung(self, client):
        from engine.progressions import LADDERS

        html = client.get("/about/calculations/progressions/").content.decode()
        for ladder in LADDERS.values():
            for rung in ladder:
                assert rung.summary() in html


class TestRegistry:
    @pytest.mark.parametrize("calc", CALCULATIONS, ids=SLUGS)
    def test_points_at_files_that_exist(self, calc):
        assert (ROOT / calc.module).is_file()
        assert (ROOT / calc.tests).is_file()
        assert (ROOT / "templates" / calc.template).is_file()

    def test_slugs_are_unique(self):
        assert len(SLUGS) == len(set(SLUGS))

    def test_every_engine_model_has_a_page(self):
        """A new engine module needs a page (or an entry in the list below)."""
        # power_profile composes curve + ftp; load is the registry over tss + hr
        # (explained on those two pages).
        not_a_calculation = {"__init__.py", "power_profile.py", "load.py"}
        modules = {p.name for p in (ROOT / "engine").glob("*.py")} - not_a_calculation
        explained = {Path(c.module).name for c in CALCULATIONS}
        assert modules == explained
