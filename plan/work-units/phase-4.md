# Phase 4 work units

## T4.1 — Replay harness and all baseline arms

- **Description:** Run fixed model, cheapest eligible, rule-based, lightweight, hybrid and ablations on the same requests using stored outcomes.
- **Acceptance:** every arm uses same eligible candidates and request caps; quality and cost reported per arm; replay does not claim to measure live latency.
- **Verification:** `pytest -q`; one full replay on validation
- **Dependencies:** P3 · **Files:** `backend/src/reqroute/evaluation/replay.py`, `results/replay/`
- **Owner:** Maryam + Wahida · **Scope:** M

## T4.2 — Capped live pilot and p95 gateway overhead

- **Description:** Small approved number of real calls to measure latency and gateway overhead against paired direct calls.
- **Acceptance:** provider and spend recorded before run; p95 overhead excludes generation time; live and replay reported separately.
- **Verification:** analysis plan check; overhead report reviewed
- **Dependencies:** T4.1 and budget approval · **Files:** `backend/src/reqroute/evaluation/pilot.py`, `results/pilot/`
- **Owner:** Maryam · **Scope:** M

## T4.3 — Local failure-injection suite

- **Description:** Inject connection errors, 429, slow/timeout, 5xx, malformed response and interrupted stream on local models.
- **Acceptance:** completion rate per failure type; interrupted streams split before/after first byte; zero unreported hard-rule violations.
- **Verification:** `pytest -q`; failure report against NFR-04 and NFR-05
- **Dependencies:** P2, T4.1 · **Files:** `backend/tests/faults/`, `results/failures/`
- **Owner:** Wahida + Maryam · **Scope:** M

## T4.4 — Statistics and report against NFR targets

- **Description:** Paired bootstrap, McNemar, Wilcoxon, Holm, Brier and reliability tables with intervals and sample counts.
- **Acceptance:** NFR-01 to NFR-06 each answered with evidence; simpler arm matching hybrid reported as valid finding; no target changed after test outcomes.
- **Verification:** report reviewed by Solomon and Wahida
- **Dependencies:** T4.1, T4.2, T4.3, T0.3 · **Files:** `docs/evaluation/report.md`
- **Owner:** Wahida · **Scope:** M

## T4.5 — New-model onboarding script (extension)

- **Description:** Wrap evaluation harness so a new deployment can be benchmarked on a stratified calibration subset and get an evidence level.
- **Acceptance:** unbenchmarked model not selectable by learned router; results create new EvaluationRecord rows without rebuilding prompt index; estimated cost shown before run.
- **Verification:** script tested with local model only
- **Dependencies:** T4.1 and all Must items green · **Files:** `scripts/onboard_model.py`
- **Owner:** Solomon · **Scope:** M
