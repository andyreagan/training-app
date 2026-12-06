# training-app

A planning and analytics tool for cyclists who train with power: a workout
library built on progression ladders, a training calendar, Strava sync,
fatigue tracking (CTL/ATL/TSB), power curves and FTP estimates, HR-based load
for rides without a power meter, difficulty prediction, and ZWO/ERG/FIT
workout export.

Running at **https://training.andyreagan.com**.

- Try it without signing up: https://training.andyreagan.com/demo/
- What it does, how the numbers are computed, the data models:
  https://training.andyreagan.com/about/
- Why it is shaped the way it is: [docs/product-model.md](docs/product-model.md)
- How the code is organised: [docs/architecture.md](docs/architecture.md)
- How to contribute: [CONTRIBUTING.md](CONTRIBUTING.md)

## Quick start

Needs [uv](https://docs.astral.sh/uv/) and Python 3.12. SQLite is used when no
Postgres is configured, so there is nothing else to install.

```bash
uv sync --extra dev
uv run python manage.py migrate
uv run python manage.py setup_demo     # workout library + a seeded demo rider
uv run python manage.py runserver      # http://localhost:8000/demo/
```

For your own account instead of the demo: `python manage.py seed_plans`, then
register at `/accounts/register/` (or `createsuperuser`).

## Tests

```bash
uv run pytest tests/unit          # engine maths + module boundaries, no database
uv run pytest tests/views         # Django views, demo mode, migrations
uv run pytest tests/integration   # Strava sync against the bundled mock Strava
uv run playwright install chromium && uv run pytest tests/e2e
uv run ruff check . && uv run ruff format --check .
```

## Layout

```
engine/        the maths: plain Python, no Django (enforced by a test)
  progressions.py   zone ladders: score → interval structure
  tss.py            normalized power, IF, TSS
  banister.py       CTL / ATL / TSB
  power.py          power curve, power profile, FTP estimate
  hr.py             HR-based TSS, effort from HR, HR-adjusted FTP
  difficulty.py     predicted difficulty distribution
  exports/          ZWO / ERG / FIT writers + format registry
apps/          Django apps: models, views, URLs
  accounts/         User, FTP + weight history, auth, profile
  plans/            workout library, plans, progression scores
  scheduler/        calendar + JSON API
  integrations/     Activity model, activity pages, strava/ (OAuth, client, sync)
  fatigue/          fatigue page + APIs; queries.py turns rows into daily load
  difficulty/       gathers scores + form for the difficulty model
  devices/          workout file download
  demo/             demo login, banner, seeder, reset command
  pages/            dashboard, About
  mock_strava/      fake Strava API, tests only
config/        settings, root URLs
templates/     one folder per app
tests/         unit / views / integration / e2e
deploy/        deploy script
```

## Demo mode

`/demo/` logs a visitor in as a shared `demo` user. `apps/demo/seed.py`
generates its data (three months of rides with power and HR streams, FTP and
weight history, a plan, a calendar) relative to today, the same every time.

```bash
python manage.py setup_demo          # create or reset once
python manage.py setup_demo --loop   # reset now, then on every boundary
```

In production the `demo-reset` service in `docker-compose.yml` runs the loop,
so the account is rebuilt on the hour. The demo user can change anything it
owns; it cannot connect Strava. A reset does not log visitors out.

| Variable             | Default            | Purpose                                   |
|----------------------|--------------------|-------------------------------------------|
| `DEMO_ENABLED`       | `true`             | `false` removes `/demo/` and the links    |
| `DEMO_RESET_SECONDS` | `3600`             | reset interval, aligned to the clock      |
| `DEMO_USERNAME`      | `demo`             | username of the demo account              |
| `DEMO_PASSWORD`      | `demo1234`         | its password (not secret)                 |
| `DEMO_EMAIL`         | `demo@example.com` | its email                                 |

If nothing ever runs `setup_demo`, there is no demo user and `/demo/` just
sends people to the login page.

## Deployment

Docker Compose: Postgres, the Django app under gunicorn, the demo reset loop,
and a Cloudflare tunnel. Copy `.env.example` to `.env` on the host and fill it
in, then from a checkout:

```bash
deploy/deploy.sh      # dumps the database, rsyncs the tree, rebuilds, smoke-tests
```

`DEPLOY_HOST`, `DEPLOY_DIR` and `DEPLOY_URL` override the defaults. Database
dumps land in `backups/` on the host (the last ten are kept).

Strava needs an API application (`STRAVA_CLIENT_ID`, `STRAVA_CLIENT_SECRET`)
with the callback domain set to the site's host.

## Open items

Known gaps, roughly in order of usefulness. Each is described on the matching
page under `/about/calculations/`.

- **Progression scores do not move on their own.** They are only edited on
  the profile page. Moving them needs a link between a recorded ride and the
  workout that was planned for that day (the `ScheduledWorkout.activity` link
  exists but only the demo seeder fills it), then a rule in
  `engine/progressions.py` for how a completed or failed workout changes the
  score.
- **Choosing a training-load model.** FTP method and the fitness/fatigue time
  constants are per-rider settings. Load (TSS) is not: it is computed once
  when a ride is synced and stored on the `Activity`. Making it selectable
  means a registry in `engine/tss.py` like `METHODS` in `engine/ftp.py`, plus
  recomputing stored values when the setting or FTP history changes.
- **Difficulty model constants are hand-picked.** `engine/difficulty.py` could
  be fitted to perceived effort on completed workouts once rides are matched
  to workouts.
- **No FTP prediction.** FTP is estimated from what was ridden. A fitted
  Banister-style performance model would be a new engine module.
- **HR-based FTP adjustment is a rule of thumb**, and uses the whole ride's
  average heart rate.

## Credits

Workout ladders and plan follow Jem Arnold's
[Sustainable Training](https://sparecycles.blog/2022/01/02/sustainable-training/).
TSS/NP/IF are from Coggan and Allen; CTL/ATL/TSB is the Banister
impulse-response model.

## Licence

MIT. See [LICENSE](LICENSE).
