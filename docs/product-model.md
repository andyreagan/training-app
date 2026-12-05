# Product model

*Status: living document. Last updated 2026-06-30.*

This captures the mental model for what this app is, who it's for, and how it's
meant to be used — so that feature decisions can be checked against a shared
picture instead of drifting. It is deliberately light on implementation.

## What this is

A **planning and analytics** tool for an endurance cyclist who trains with
power. You come here to *build and adjust a training plan* and to *understand
your fitness and fatigue*. You do the actual riding somewhere else.

The organizing principle is **separation of concerns**:

- **This app owns** planning (what to do and when) and analytics (what the data
  means).
- **Execution is owned elsewhere** — Zwift, a head unit, or just riding to
  numbers on the road.
- **Strava is the system of record** for what you actually did.

The app hands work *out* (as exported workout files or on-screen targets) and
reads results *back* (via Strava). It does not try to be in the room while you
ride.

## Non-goals

These are intentional. They are what keep this from becoming a Strava-flavored
TrainerRoad clone. Adding any of them should be a deliberate, argued decision —
not a drift.

- **No in-app workout player.** No real-time interval guidance, no "ride the
  workout" screen.
- **No trainer/device control.** No Bluetooth/ANT+/FTMS, no ERG-mode driving.
  We export files that *other* apps execute.
- **No ML / daily adaptive re-planning engine.** We are not building Join's or
  Vektor's continuous auto-replan. (See philosophy below for why we don't need
  to.)
- **No native mobile app.** Web is the surface.
- **No social layer.** No feed, following, kudos, or leaderboards.
- **Not the execution system of record.** Strava/Garmin hold the ground truth
  for rides; we consume it.
- **Cycling only.** Not multi-sport.

## Guiding philosophy: static plan, human in the loop

The plan is a **static prescription that a human builds and adjusts** — not an
engine that rewrites itself after every ride.

A static plan's usual weakness is that it has no inherent reason to be shaped
one way versus another. **An event date supplies that reason.** Periodization
and taper are deterministic functions of "how far away is the event," so
anchoring a plan on a date is what lets a non-adaptive plan still be *correct*.

This is why we can skip a daily-replan engine and still deliver most of its felt
value: the shape comes from the calendar and the athlete, not from an optimizer.

## The user loop

One athlete, one training week:

1. **Plan** — in the app, build or adjust the plan (eventually anchored to an
   event, using the Sustainable Training periodization).
2. **Take it with you** — export a workout file (ZWO / ERG / FIT) or just read
   the targets off the screen. *This step is convenience, not load-bearing.*
3. **Ride** — Zwift, road, head unit — wherever you actually train.
4. **It comes home** — the ride syncs device → Strava → app as a power (and HR)
   timeseries.
5. **Reconcile** — the app ties that ride to the planned workout, compares
   actual vs. prescribed, and rolls it into the fatigue model (CTL/ATL/TSB).
6. **Check in** — you see fatigue and adherence, and shape the next block
   accordingly.

Plan and reconcile are the two in-app moments; everything between them happens
elsewhere.

## Load-bearing assumptions

1. **Strava is required.** The payoff is *state reduction*: data returns exactly
   one way, so every screen can assume it exists. We delete the "did they
   connect?" and "did they remember to mark it done?" branches. This is worth
   more than the flexibility we give up.
2. **The return channel is the power timeseries, not self-reported completion.**
   We do not get "I completed the intervals" back from Strava. We get the watts.
   The working belief is that execution quality can be *derived* from the trace
   (see open questions) rather than surveyed — so we don't ask the athlete to
   self-report.
3. **Export is convenience, not the spine.** Because results return via Strava,
   the outbound file/targets are just a way to carry the prescription to the
   execution app. The loop does not depend on any particular export format.

## What exists today (the substrate)

Grounding, so the build tracks below start from a real base:

- **Analytics** — Banister CTL/ATL/TSB, a mean-maximal power curve → FTP
  estimator, and HR-based TSS. Correct and working; currently display-only.
- **Workout structure** — 7 zone "ladders" (~66 blocks) whose interval
  structure is computed from a per-zone progression score. This *is* the
  Sustainable Training model at the workout level.
- **Export** — functional ZWO, ERG, and FIT generators.
- **Ingestion** — Strava OAuth + activity sync, including per-activity power/HR
  streams.
- **A reconciliation hook that isn't wired** — `ScheduledWorkout` already has an
  optional link to an `Activity`. Nothing fills it in yet.

## The two build tracks

The usage model splits cleanly into two efforts that meet at the check-in
screen:

- **Events + periodization** — shapes the plan going *out*. Add an event (date,
  priority), and generate a plan *backward* from it through Sustainable Training
  phases, with a taper. This is Sustainable Training at the *periodization*
  level (the workout-structure level already exists).
- **Reconciliation** — interprets what comes *back*. Match a synced ride to its
  planned workout and derive how it went from the power trace.

## Open questions (not yet decided)

These were proposed but not ratified. Recorded here so they aren't mistaken for
settled decisions.

- **Matching rule.** How is a synced ride tied to a planned workout? Proposed
  default: nearest planned workout on the same date, fall back to ±1 day, with a
  manual override. *Not decided.*
- **Deriving completion from power.** Can we reconstruct interval-level execution
  by overlaying the prescribed structure onto the actual watts (did they ride /
  did they hit the intervals / how it landed vs. estimate)? Clean when the file
  was ridden in ERG mode; fuzzier for freeform outdoor rides. *Not decided.*
- **Load vs. adherence lanes.** Strava also returns commutes and group rides.
  Proposal: *everything* counts toward training load (fatigue is fatigue), but
  only matched rides count toward plan adherence — kept as two distinct numbers.
  *Not decided.*
- **Sustainable Training periodization.** How the framework sequences phases and
  zone emphasis toward an event (phase names, durations, taper length). This is
  domain knowledge the athlete/author holds; the app doesn't encode it yet.
  *Needs input.*
