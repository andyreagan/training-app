# Architecture

Two layers. `engine/` is the maths and knows nothing about Django. `apps/` is
Django: it stores things, fetches rows, hands plain values to the engine, and
renders what comes back.

```
           browser
              │
   apps/*/views.py  ── templates/
              │
   apps/*/queries.py        (rows → plain inputs)
        │           │
 apps/*/models.py   engine/*          (pure functions)
        │
     database
```

## The rules

`tests/unit/test_architecture.py` checks these by reading imports.

1. **`engine/` is pure.** No `django`, no `apps`, no `config`. Inputs and
   outputs are numbers, lists, dicts and dataclasses.
2. **Leaf apps are imported by nobody.** `apps/demo`, `apps/pages` and
   `apps/mock_strava` sit on top; other apps must not depend on them. You can
   delete `apps/demo` and its settings lines and the rest still works.
3. **No app imports another app's views.** Share behaviour through `engine/`
   or a `queries.py`.
4. **`models.py` only reaches other apps through their models.**

By convention, reads that cross app boundaries go in a `queries.py`
(`apps/fatigue/queries.py`, `apps/difficulty/queries.py`), so views stay thin
and the cross-app joins are in one known place per app.

## engine/

| Module | In | Out |
|---|---|---|
| `progressions` | zone, progression score | rung, interval structure, duration, estimated TSS |
| `tss` | 1 Hz watts, FTP, seconds | normalized power, IF, TSS |
| `banister` | daily TSS list | CTL / ATL / TSB per day, zone labels |
| `power_curve` | 1 Hz watts (one or many rides) | mean-maximal power curve, merged best-of curve |
| `ftp` | watts or a power curve; optionally HR | FTP estimate (lowest of the `METHODS`), HR-adjusted FTP |
| `power_profile` | per-ride curves | merged curve + FTP estimate (composes the two above) |
| `hr` | HR stream or average, max/resting HR | hrTSS, effort estimate |
| `load` | a ride summary, the rider's FTP/HR settings, optionally a model name | load, plus the name and version of the model that scored it (`MODELS` registry over `tss` and `hr`) |
| `difficulty` | workout score, athlete score, TSB, intended effort | probability over five difficulty levels |
| `exports` | a workout (anything with `name`, `slug`, `description`, `structure`), FTP | file bytes; `FORMATS` registry |

The interval structure of a workout is never stored. A `WorkoutBlock` row is
just (zone, score); `engine.progressions.compute_structure` turns that into
steps every time it is needed. Changing a ladder is therefore a code change,
followed by `seed_plans` to refresh the cached duration/TSS on the rows.

## apps/

Model dependencies, lowest first:

```
accounts      User, FTPHistory, WeightHistory
plans         WorkoutBlock, TrainingPlan, PlanBlock, UserPlan, UserProgressionScores
integrations  Activity
scheduler     ScheduledWorkout → WorkoutBlock, Activity (optional)
```

Apps without models:

- `fatigue`: `queries.py` builds daily load (recorded rides, plus planned
  workouts for future days) and runs `engine.banister`; views serve the chart
  page and JSON.
- `difficulty`: `queries.py` gathers the athlete's scores and TSB and calls
  `engine.difficulty`.
- `devices`: one view that looks a format up in `engine.exports.FORMATS`.
- `demo`: see below.
- `pages`: dashboard, About, and one page per calculation under
  `/about/calculations/` (registry in `apps/pages/calculations.py`; worked
  examples are computed by the engine on each request). The About tables are built from
  `engine.progressions.LADDERS` and `engine.exports.FORMATS`, so they follow
  the code.

### Data sources

`apps/integrations/models.py` defines `Activity`, which is source-neutral
(`source`, `external_id`, summary numbers, `power_data` / `hr_data` JSON
streams, `raw_data`). Each source is a subpackage:

```
apps/integrations/strava/
  client.py   HTTP + token refresh
  sync.py     sync_user(), upsert_activity(), apply_streams()
  views.py    OAuth connect / callback / disconnect, sync button
  urls.py
```

`sync.py` scores each ride with `apps/integrations/scoring.py`, which calls
`engine.load.score` with the FTP in effect on the ride date and the rider's
chosen load model. A second source should do the same so rides are
comparable.

An `Activity` stores `load` plus `load_model`, `load_model_version` and
`load_scored_at`: which engine model produced the number, at which version,
and when. `scoring.rescore_user` recomputes from what is stored on the
activity; the app calls it when a rider changes their load model, FTP
history, or max/resting HR, and `manage.py rescore --stale` re-scores rows
whose model version is behind the code. A load with a blank `load_model` was
entered by hand and is never re-scored.

### Demo

```
apps/demo/
  conf.py                 settings access, reset timing
  middleware.py           request.is_demo; blocks Strava views for the demo user
  context_processors.py   `demo` in templates (banner, links)
  views.py, urls.py       /demo/ auto-login
  seed.py                 reset_demo(): wipe + regenerate the demo rider
  management/commands/setup_demo.py   one-shot or --loop
```

The seeder builds rides from interval targets (so power curves and FTP
estimates look right) and scores them with the same engine functions as the
Strava sync. It is deterministic: same athlete after every reset.

## Request examples

*Fatigue chart*: `fatigue.views.fatigue_data_api` → `fatigue.queries.daily_metrics`
(Activity rows → daily TSS, ScheduledWorkout rows → planned TSS) →
`engine.banister.compute` → JSON → Chart.js.

*Strava sync*: `strava.views.strava_sync` → `strava.sync.sync_user` →
`StravaClient.get_activities` → `upsert_activity` (`scoring.score_activity` → `engine.load`)
→ `sync_streams`.

*Workout download*: `devices.views.download_workout` →
`engine.exports.FORMATS[fmt].generate(workout, ftp)`.
