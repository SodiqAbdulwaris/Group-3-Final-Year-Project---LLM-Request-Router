# Phase 3 work units

## T3.1 — Inspect dataset, check licence/coverage, create grouped split

- **Description:** Load chosen scored dataset, check licence and aligned outcomes, create train/validation/test splits with duplicates grouped.
- **Acceptance:** dataset revision, hashes, licence and coverage recorded; related prompts stay in one partition; test partition locked and unread by fitting code.
- **Verification:** split manifest reviewed; leakage test passes
- **Dependencies:** T0.3 · **Files:** `data/`, `backend/src/reqroute/domain/evidence/data.py`
- **Owner:** Wahida + Solomon · **Scope:** M

## T3.2 — Embed permitted requests and build exact k-NN index

- **Description:** Embed allowed historical prompts and retrieve k nearest neighbours for a new request.
- **Acceptance:** index contains only permitted records; query returns neighbour IDs and similarities, not scores; re-embedding creates a new versioned index.
- **Verification:** `pytest -q`; embedding time measured on a laptop
- **Dependencies:** T3.1 · **Files:** `backend/src/reqroute/domain/evidence/embed.py`, `index.py`
- **Owner:** Solomon · **Scope:** M

## T3.3 — Task classifier, capability needs and difficulty feature

- **Description:** Add small classifier and difficulty signal; rules still override any predicted capability need.
- **Acceptance:** task label and capability needs produced; classifier result never weakens explicit client restriction; difficulty from training data only.
- **Verification:** `pytest -q`; rule-versus-classifier conflict test
- **Dependencies:** T3.2 · **Files:** `backend/src/reqroute/domain/evidence/classify.py`
- **Owner:** Solomon · **Scope:** M

## T3.4 — Quality estimator with insufficient-evidence flag

- **Description:** Start with calibrated similarity-weighted votes; keep a simple learned comparator available. Flag thin evidence rather than guessing.
- **Acceptance:** each candidate gets a quality estimate or explicit insufficient-evidence flag; no scored neighbours means no invented score; calibration fitted only on train/validation.
- **Verification:** `pytest -q`; Brier score reported on validation
- **Dependencies:** T3.3 · **Files:** `backend/src/reqroute/domain/predict/`
- **Owner:** Solomon + Wahida · **Scope:** M

## T3.5 — Selector uses predicted quality, cost and latency

- **Description:** Replace static selection with F(q) = quality floor, cost cap and deadline; keep cheapest-feasible and deterministic tie-break.
- **Acceptance:** flagged models excluded or handled by agreed P7 rule; cost and latency estimates come from stored facts; empty F(q) returns explicit infeasible.
- **Verification:** `pytest -q`; replay one request from each of the three walkthrough examples
- **Dependencies:** T3.4, T2.4 · **Files:** `backend/src/reqroute/domain/routing/selector.py`
- **Owner:** Solomon + Maryam · **Scope:** M
