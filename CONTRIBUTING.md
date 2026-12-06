# Contributing

Issues and pull requests are welcome. Read
[docs/product-model.md](docs/product-model.md) first if you are proposing a
feature: it lists what the app deliberately does not do.

## Setup

```bash
uv sync --extra dev
uv run python manage.py migrate
uv run python manage.py setup_demo
uv run python manage.py runserver      # http://localhost:8000/demo/
uv run pre-commit install              # optional: ruff on commit
```

## Before opening a PR

```bash
uv run ruff check . && uv run ruff format --check .
uv run pytest tests/unit tests/views tests/integration
```

CI runs the same, plus the Playwright tests in `tests/e2e`.

## Where things go

[docs/architecture.md](docs/architecture.md) has the full picture. The short
version: maths goes in `engine/` (no Django), storage and pages go in `apps/`.

| You want to… | Touch |
|---|---|
| Add a workout export format | `engine/exports/<fmt>.py`, one entry in `engine/exports/__init__.py`, tests in `tests/unit/test_generators.py` |
| Change a ladder or rung | `LADDERS` in `engine/progressions.py`, `tests/unit/test_progressions.py`, then `manage.py seed_plans` |
| Improve the fatigue model | `engine/banister.py`, `tests/unit/test_banister.py` |
| Add or change an FTP estimation method | `engine/ftp.py` (append to `METHODS`), `tests/unit/test_ftp.py` |
| Change the power curve | `engine/power_curve.py`, `tests/unit/test_power_curve.py` |
| Add a training-load model | a scoring function appended to `MODELS` in `engine/load.py`, `tests/unit/test_load.py` |
| Change the numbers an existing load model gives | the model's module, **and raise its `version` in `engine/load.py`**, then `manage.py rescore --stale` |
| Change HR-based load | `engine/hr.py`, `tests/unit/test_hr.py` |
| Replace the difficulty model | `engine/difficulty.py` (keep `predict()`'s signature), `tests/unit/test_difficulty.py` |
| Add a data source | new subpackage next to `apps/integrations/strava/` writing `Activity` rows; add its value to `DataSource` |
| Add a training plan | `apps/plans/management/commands/seed_plans.py` |
| Change what the demo shows | `apps/demo/seed.py`, `tests/views/test_demo.py` |
| Add a per-rider model setting | field on `User` (`apps/accounts/models.py`), `ModelSettingsForm`, pass it to the engine call in the app's `queries.py`/view, reset it in `apps/demo/seed.py` |
| Explain a calculation on the site | `templates/pages/calc/<slug>.html` plus one entry in `apps/pages/calculations.py`; a new `engine/` module needs one (a test checks) |
| Update the About page | `templates/pages/about.html` (tables come from the engine via `apps/pages/views.py`) |

## Rules

- `engine/` imports nothing from Django or `apps/`. If a function needs a
  queryset, it belongs in an app's `queries.py`, which then calls the engine
  with plain values.
- Engine changes come with unit tests. They run in a couple of seconds and
  need no database.
- Cross-app reads go in `queries.py`, not in views.
- Nothing imports `apps/demo`, `apps/pages` or `apps/mock_strava`.
- Schema changes need a migration, and a data migration if existing rows
  would otherwise lose information.
- Format with ruff (line length 100).

`tests/unit/test_architecture.py` enforces the import rules.
