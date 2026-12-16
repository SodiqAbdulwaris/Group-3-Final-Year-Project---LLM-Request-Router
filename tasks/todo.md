# Task list — Group 3 LLM Request Router

Task list target for `tasks/plan.md`. This is the build checklist. Do not start a task until its dependencies are checked.

Assumed verification commands (update in T0.1 if the stack changes): `pytest -q`, `ruff check .`, and a manual HTTP request with `curl` or an OpenAI-compatible client.

---

## Phase 0 — Decision freeze

### T0.1 — Freeze scope, stack and open decisions
- [ ] **Description:** Decide the technology stack, evaluated pool, local cost basis, privacy attribute, retry rules, insufficient-evidence rule and Adriel's role. Record each as a dated note under `docs/decisions/`.
- [ ] **Acceptance criteria:**
  - [ ] Every version-one `[Open decision]` from walkthrough section 13 has a choice, reason, date and owner.
  - [ ] Supervisor sign-off items (P8, S1, R4, N1, N3) are either recorded as approved or escalated in writing.
  - [ ] `tasks/plan.md` working assumptions are corrected if needed.
- [ ] **Verification:** team lead reviews the decision notes and ticks the P0 checkpoint.
- [ ] **Dependencies:** None.
- [ ] **Files likely touched:** `docs/decisions/*.md`, `tasks/plan.md`, `docs/tasks.md`.
- [ ] **Owner:** Solomon + Waris.
- [ ] **Scope:** M.

### T0.2 — Freeze API and error contract
- [ ] **Description:** Define the exact OpenAI-compatible request shape, how a client asks the router to choose, how policy is named, and the error types returned with correlation IDs.
- [ ] **Acceptance criteria:**
  - [ ] One example request and one example response/error are written down.
  - [ ] Error types include validation, authentication, infeasible, budget, execution, exhausted and cancelled.
  - [ ] Frontend and backend owners confirm the shapes.
- [ ] **Verification:** contract reviewed in T0.1 meeting; one sample request is accepted by the agreed shape.
- [ ] **Dependencies:** T0.1.
- [ ] **Files likely touched:** `docs/decisions/api-contract.md`, `docs/api/*.md`.
- [ ] **Owner:** Waris + Maryam, with Kabiru consulted.
- [ ] **Scope:** S.

### T0.3 — Freeze evaluation protocol before test outcomes
- [ ] **Description:** Fix the quality score, non-inferiority margin, primary latency measure, sample sizes, stopping rule and analysis methods before the held-out test set is touched.
- [ ] **Acceptance criteria:**
  - [ ] NFR-01 to NFR-06 targets are copied into the analysis plan unchanged.
  - [ ] Baselines and ablations are listed exactly as in walkthrough section 11.3.
  - [ ] Split manifest with grouped duplicates is recorded.
- [ ] **Verification:** Wahida and Solomon sign the analysis plan; test partition remains unread.
- [ ] **Dependencies:** T0.1.
- [ ] **Files likely touched:** `docs/evaluation/analysis-plan.md`, `data/splits/*`.
- [ ] **Owner:** Wahida + Solomon.
- [ ] **Scope:** M.

### Checkpoint P0 — Plan approved
- [ ] All T0 tasks checked.
- [ ] Team lead approves `tasks/plan.md`.
- [ ] Supervisor sign-off items recorded or escalated.
- [ ] No code written before this checkpoint.

---

## Phase 1 — Walking skeleton

### T1.1 — Create repo skeleton, config and test runner
- [ ] **Description:** Create the application package, configuration loading, logging format and minimal test suite.
- [ ] **Acceptance criteria:**
  - [ ] `pytest -q` runs and passes with at least one smoke test.
  - [ ] Config loads database URL, provider references and log level from environment.
  - [ ] Logging never prints a prompt or credential by default.
- [ ] **Verification:** `pytest -q`; start the app and check `/healthz` or equivalent.
- [ ] **Dependencies:** P0.
- [ ] **Files likely touched:** `pyproject.toml`, `src/`, `tests/`, `.env.example`.
- [ ] **Owner:** Waris.
- [ ] **Scope:** S.

### T1.2 — Registry schema and seed one authorised local deployment
- [ ] **Description:** Create versioned registry tables and seed one local Ollama deployment with capability, context, price basis and policy.
- [ ] **Acceptance criteria:**
  - [ ] Model, Capability, Deployment, PriceVersion and PolicyVersion tables exist with migrations.
  - [ ] Adding a non-authorised private/local endpoint is rejected.
  - [ ] Price and policy changes create new versions instead of overwriting history.
- [ ] **Verification:** migration runs; seed script completes; forbidden endpoint test passes.
- [ ] **Dependencies:** T1.1.
- [ ] **Files likely touched:** `src/db/`, `migrations/`, `scripts/seed_local.py`, `tests/test_registry.py`.
- [ ] **Owner:** Waris + Maryam.
- [ ] **Scope:** M.

### T1.3 — API endpoint with auth, validation and correlation ID
- [ ] **Description:** Implement the agreed OpenAI-compatible endpoint with client-key check, payload validation and correlation ID on every response.
- [ ] **Acceptance criteria:**
  - [ ] Valid request reaches the router; missing or wrong key stops before routing.
  - [ ] Oversized or malformed payload returns a validation error.
  - [ ] Every response or error carries a correlation ID.
- [ ] **Verification:** manual `curl` calls for valid, unauthenticated and bad-payload cases.
- [ ] **Dependencies:** T0.2, T1.1.
- [ ] **Files likely touched:** `src/api/`, `tests/test_api.py`.
- [ ] **Owner:** Maryam + Waris.
- [ ] **Scope:** M.

### T1.4 — Hard filter and explicit infeasible result
- [ ] **Description:** Implement capability, context, privacy, health and preliminary affordability filters.
- [ ] **Acceptance criteria:**
  - [ ] A model missing a required capability or context is excluded.
  - [ ] A deployment outside the allowed data location is excluded.
  - [ ] Empty candidate set returns explicit infeasible; no model is called.
- [ ] **Verification:** `pytest -q` with scenario tests for each exclusion reason.
- [ ] **Dependencies:** T1.2, T1.3.
- [ ] **Files likely touched:** `src/routing/filter.py`, `tests/test_filter.py`.
- [ ] **Owner:** Solomon + Waris.
- [ ] **Scope:** M.

### T1.5 — Static cheapest-feasible selection and one real Ollama call
- [ ] **Description:** Choose the cheapest candidate using stored cost facts and call the local deployment through the adapter.
- [ ] **Acceptance criteria:**
  - [ ] Selection uses cost, with latency then deployment ID as tie-break.
  - [ ] One real local request completes through the adapter.
  - [ ] Decision log records chosen model and exclusions without prompt text.
- [ ] **Verification:** `pytest -q`; manual request to local Ollama returns a response.
- [ ] **Dependencies:** T1.4.
- [ ] **Files likely touched:** `src/routing/select.py`, `src/adapters/ollama.py`, `tests/test_select.py`.
- [ ] **Owner:** Solomon + Waris.
- [ ] **Scope:** M.

### Checkpoint P1 — Local end-to-end path works
- [ ] One local request succeeds end to end.
- [ ] Infeasible request calls no model.
- [ ] No raw prompt or credential appears in logs.
- [ ] Team lead reviews before Phase 2.

---

## Phase 2 — Money and reliability

### T2.1 — Hosted OpenAI-compatible adapter with protected secret reference
- [ ] **Description:** Add one hosted adapter using a secret reference, not a key stored in the registry.
- [ ] **Acceptance criteria:**
  - [ ] One hosted deployment can be registered and tested without printing the key.
  - [ ] Adapter returns explicit usage and error information.
  - [ ] Endpoint authorisation rules still apply.
- [ ] **Verification:** `pytest -q`; one capped test call if approved; secret-in-logs check.
- [ ] **Dependencies:** P1.
- [ ] **Files likely touched:** `src/adapters/openai_compatible.py`, `tests/test_hosted_adapter.py`, `.env.example`.
- [ ] **Owner:** Waris.
- [ ] **Scope:** M.

### T2.2 — Budget reservation, reconciliation and held uncertain spend
- [ ] **Description:** Add the runtime tables and transaction logic for reserving conservative spend before dispatch and reconciling after.
- [ ] **Acceptance criteria:**
  - [ ] Reservation uses input and output caps and fails before dispatch if unaffordable.
  - [ ] Known usage replaces the reservation.
  - [ ] Timeout or missing usage leaves the reservation held.
- [ ] **Verification:** `pytest -q` with concurrent reservation test and timeout case.
- [ ] **Dependencies:** T2.1.
- [ ] **Files likely touched:** `src/accounting/`, `src/db/`, `tests/test_accounting.py`.
- [ ] **Owner:** Maryam.
- [ ] **Scope:** M.

### T2.3 — Health tracking and closed/open/half-open breaker
- [ ] **Description:** Record health events and block deployments whose breaker is open; allow bounded half-open probes.
- [ ] **Acceptance criteria:**
  - [ ] Qualifying failures open the breaker after the agreed threshold.
  - [ ] Open deployment is excluded from the hard filter.
  - [ ] Half-open allows only the agreed number of probes.
- [ ] **Verification:** `pytest -q` with state-transition tests.
- [ ] **Dependencies:** T2.2, and R1 decision from T0.1.
- [ ] **Files likely touched:** `src/health/`, `tests/test_breaker.py`.
- [ ] **Owner:** Solomon + Maryam.
- [ ] **Scope:** M.

### T2.4 — Bounded fallback with rechecks and safety rules
- [ ] **Description:** On eligible failures, re-run filters with the remaining budget/deadline and try another deployment; never splice or retry unsafe calls.
- [ ] **Acceptance criteria:**
  - [ ] Retry only for the approved failure list.
  - [ ] Every new attempt consumes one allowance and rechecks hard rules.
  - [ ] Stream after first byte and unsafe-retry case return explicit errors, not a second model call.
- [ ] **Verification:** `pytest -q` with timeout, unsafe-retry and interrupted-stream tests.
- [ ] **Dependencies:** T2.3.
- [ ] **Files likely touched:** `src/routing/fallback.py`, `src/executor/`, `tests/test_fallback.py`.
- [ ] **Owner:** Solomon + Waris.
- [ ] **Scope:** M.

### Checkpoint P2 — Reliability path works
- [ ] Timeout triggers fallback within the attempt limit.
- [ ] Breaker opens and excludes the failed deployment.
- [ ] Uncertain spend stays reserved.
- [ ] No unsafe retry and no stream splicing.

---

## Phase 3 — Prompt-aware evidence

### T3.1 — Inspect dataset, check licence/coverage and create grouped split
- [ ] **Description:** Load the chosen scored dataset, check licence and aligned outcomes, and create train/validation/test splits with duplicates grouped.
- [ ] **Acceptance criteria:**
  - [ ] Dataset revision, hashes, licence and coverage are recorded.
  - [ ] Related prompts stay in one partition.
  - [ ] Test partition is locked and unread by fitting code.
- [ ] **Verification:** split manifest reviewed; leakage test passes.
- [ ] **Dependencies:** T0.3.
- [ ] **Files likely touched:** `data/`, `src/evaluation/data.py`, `tests/test_splits.py`.
- [ ] **Owner:** Wahida + Solomon.
- [ ] **Scope:** M.

### T3.2 — Embed permitted requests and build exact k-NN index
- [ ] **Description:** Embed allowed historical prompts and retrieve the k nearest neighbours for a new request.
- [ ] **Acceptance criteria:**
  - [ ] Index contains only permitted historical records.
  - [ ] Query returns neighbour IDs and similarities, not scores.
  - [ ] Re-embedding with a different model produces a new versioned index.
- [ ] **Verification:** `pytest -q`; embedding time measured on a laptop.
- [ ] **Dependencies:** T3.1.
- [ ] **Files likely touched:** `src/evidence/embed.py`, `src/evidence/index.py`, `tests/test_index.py`.
- [ ] **Owner:** Solomon.
- [ ] **Scope:** M.

### T3.3 — Task classifier, capability needs and difficulty feature
- [ ] **Description:** Add the small classifier and difficulty signal; rules still override any predicted capability need.
- [ ] **Acceptance criteria:**
  - [ ] Task label and capability needs are produced for a request.
  - [ ] A classifier result never weakens an explicit client restriction.
  - [ ] Difficulty is produced from training data only.
- [ ] **Verification:** `pytest -q`; rule-versus-classifier conflict test.
- [ ] **Dependencies:** T3.2.
- [ ] **Files likely touched:** `src/evidence/classify.py`, `tests/test_classify.py`.
- [ ] **Owner:** Solomon.
- [ ] **Scope:** M.

### T3.4 — Quality estimator with insufficient-evidence flag
- [ ] **Description:** Start with calibrated similarity-weighted votes; keep a simple learned comparator available. Flag thin evidence rather than guessing.
- [ ] **Acceptance criteria:**
  - [ ] Each remaining model gets a quality estimate or an explicit insufficient-evidence flag.
  - [ ] A model with no scored neighbours is never given an invented score.
  - [ ] Calibration is fitted only on train/validation data.
- [ ] **Verification:** `pytest -q`; Brier score reported on validation.
- [ ] **Dependencies:** T3.3.
- [ ] **Files likely touched:** `src/predict/`, `tests/test_predict.py`.
- [ ] **Owner:** Solomon + Wahida.
- [ ] **Scope:** M.

### T3.5 — Selector uses predicted quality, cost and latency
- [ ] **Description:** Replace static selection with F(q) = quality floor, cost cap and deadline; keep cheapest-feasible and deterministic tie-break.
- [ ] **Acceptance criteria:**
  - [ ] Flagged models are excluded or handled by the agreed P7 rule.
  - [ ] Ĉ and L̂ come from stored cost/latency facts.
  - [ ] Empty F(q) returns explicit infeasible.
- [ ] **Verification:** `pytest -q`; replay one request from each of the three walkthrough examples.
- [ ] **Dependencies:** T3.4, T2.4.
- [ ] **Files likely touched:** `src/routing/select.py`, `tests/test_hybrid_select.py`.
- [ ] **Owner:** Solomon + Maryam.
- [ ] **Scope:** M.

### Checkpoint P3 — Hybrid path works on validation
- [ ] Hybrid route runs on validation requests.
- [ ] Each signal can be switched off for an ablation.
- [ ] Insufficient evidence is visible in the decision log.
- [ ] Predictor does not touch test outcomes.

---

## Phase 4 — Evaluation

### T4.1 — Replay harness and all baseline arms
- [ ] **Description:** Run fixed model, cheapest eligible, rule-based, lightweight, hybrid and ablations on the same requests using stored outcomes.
- [ ] **Acceptance criteria:**
  - [ ] Every arm uses the same eligible candidates and request caps.
  - [ ] Quality and cost are reported per arm from replay.
  - [ ] Replay does not claim to measure live latency.
- [ ] **Verification:** `pytest -q`; one full replay run on validation.
- [ ] **Dependencies:** P3.
- [ ] **Files likely touched:** `src/evaluation/replay.py`, `tests/eval/`, `results/`.
- [ ] **Owner:** Maryam + Wahida.
- [ ] **Scope:** M.

### T4.2 — Capped live pilot and p95 gateway overhead
- [ ] **Description:** Run a small approved number of real calls to measure latency and gateway overhead against paired direct calls.
- [ ] **Acceptance criteria:**
  - [ ] Provider and spend amount are recorded before the run.
  - [ ] p95 gateway overhead is measured excluding generation time.
  - [ ] Live and replay results are reported separately.
- [ ] **Verification:** analysis plan check; overhead report reviewed.
- [ ] **Dependencies:** T4.1, supervisor/budget approval.
- [ ] **Files likely touched:** `src/evaluation/pilot.py`, `results/pilot/`.
- [ ] **Owner:** Maryam.
- [ ] **Scope:** M.

### T4.3 — Local failure-injection suite
- [ ] **Description:** Inject connection errors, 429, slow/timeout, 5xx, malformed response and interrupted stream on local models.
- [ ] **Acceptance criteria:**
  - [ ] Completion rate is reported per injected failure type.
  - [ ] Interrupted streams are split into before-first-byte and after-first-byte cases.
  - [ ] Zero unreported hard-rule violations.
- [ ] **Verification:** `pytest -q`; failure report reviewed against NFR-04 and NFR-05.
- [ ] **Dependencies:** P2, T4.1.
- [ ] **Files likely touched:** `tests/faults/`, `src/evaluation/faults.py`, `results/failures/`.
- [ ] **Owner:** Wahida + Maryam.
- [ ] **Scope:** M.

### T4.4 — Statistics and report against NFR targets
- [ ] **Description:** Produce paired bootstrap, McNemar, Wilcoxon, Holm, Brier and reliability-table results with intervals and sample counts.
- [ ] **Acceptance criteria:**
  - [ ] NFR-01 to NFR-06 are each answered with evidence.
  - [ ] A simpler arm matching the hybrid is reported as a valid finding.
  - [ ] No target is changed after test outcomes are seen.
- [ ] **Verification:** report reviewed by Solomon and Wahida.
- [ ] **Dependencies:** T4.1, T4.2, T4.3, T0.3.
- [ ] **Files likely touched:** `docs/evaluation/report.md`, `results/`.
- [ ] **Owner:** Wahida.
- [ ] **Scope:** M.

### T4.5 — New-model onboarding script (extension)
- [ ] **Description:** Wrap the evaluation harness so a new deployment can be benchmarked on a stratified calibration subset and get an evidence level.
- [ ] **Acceptance criteria:**
  - [ ] Unbenchmarked model is not selectable by the learned router.
  - [ ] Results create new EvaluationRecord rows without rebuilding the prompt index.
  - [ ] Estimated cost is shown before the run.
- [ ] **Verification:** script tested with a local model only.
- [ ] **Dependencies:** T4.1 and all Must items green.
- [ ] **Files likely touched:** `scripts/onboard_model.py`, `src/evaluation/onboarding.py`.
- [ ] **Owner:** Solomon.
- [ ] **Scope:** M.

### Checkpoint P4 — Evaluation complete
- [ ] All arms scored on the same requests.
- [ ] Results include intervals and sample counts.
- [ ] Test partition untouched until analysis plan was frozen.
- [ ] NFR targets answered with evidence.

---

## Phase 5 — Operations and defence

### T5.1 — Monitoring view or export
- [ ] **Description:** Provide a read-only view/export of active pool, health, reservations, aggregate quality, calibration and latency.
- [ ] **Acceptance criteria:**
  - [ ] Shows units and sample counts.
  - [ ] No raw prompts or credentials are visible.
  - [ ] Decision logs can be exported for the report.
- [ ] **Verification:** manual review by team lead.
- [ ] **Dependencies:** P2, P3.
- [ ] **Files likely touched:** `src/monitoring/`, `frontend/` or `scripts/export_monitoring.py`.
- [ ] **Owner:** Kabiru.
- [ ] **Scope:** M.

### T5.2 — Security checks
- [ ] **Description:** Verify SSRF checks, secret handling, endpoint authorisation and log redaction across the whole app.
- [ ] **Acceptance criteria:**
  - [ ] Forbidden local/private endpoint is rejected unless explicitly authorised.
  - [ ] No secret is stored in the registry or printed in logs.
  - [ ] Decision log contains no raw prompt text.
- [ ] **Verification:** `pytest -q` security tests plus manual log scan.
- [ ] **Dependencies:** T2.1, T1.3.
- [ ] **Files likely touched:** `tests/test_security.py`, `src/security/`.
- [ ] **Owner:** Waris + Maryam.
- [ ] **Scope:** S.

### T5.3 — Deployment and API documentation
- [ ] **Description:** Document how to install, configure, run, test and call the router with one hosted and one local deployment.
- [ ] **Acceptance criteria:**
  - [ ] Quickstart works from a clean machine.
  - [ ] API examples match the frozen T0.2 contract.
  - [ ] Cost and privacy assumptions are stated plainly.
- [ ] **Verification:** another teammate follows the guide without help.
- [ ] **Dependencies:** P2, T0.2.
- [ ] **Files likely touched:** `README.md`, `docs/api/`, `docs/deployment/`.
- [ ] **Owner:** Kabiru + Wahida.
- [ ] **Scope:** M.

### T5.4 — Decision log and defence questions
- [ ] **Description:** Collect all dated decisions, open decisions, limitations and likely defence answers in one place.
- [ ] **Acceptance criteria:**
  - [ ] Every section 13 decision has a recorded status.
  - [ ] Illustrative numbers are clearly separated from measured results.
  - [ ] Known limitations are stated honestly.
- [ ] **Verification:** supervisor or team lead review.
- [ ] **Dependencies:** P4.
- [ ] **Files likely touched:** `docs/decisions/`, `docs/defence/`.
- [ ] **Owner:** Wahida + Solomon.
- [ ] **Scope:** S.

### Checkpoint P5 — Ready for review
- [ ] All Must requirements are green.
- [ ] All extensions are labelled and not presented as evaluated results.
- [ ] Security and documentation checks pass.
- [ ] Team lead approves submission readiness.

---

## Notes on task ownership

- **Solomon:** project lead, routing algorithm and ML tasks (T0.1, T3.2–T3.5, T4.5).
- **Waris:** architecture, model integration, API and database foundations (T0.2, T1.1–T1.3, T2.1, T5.2).
- **Maryam:** backend, API, database and evaluation harness (T1.2, T1.3, T2.2, T4.1–T4.3).
- **Wahida:** architecture, documentation and evaluation/statistics (T0.3, T3.1, T3.4, T4.1, T4.3, T4.4, T5.3, T5.4).
- **Kabiru:** frontend, backend and documentation (T5.1, T5.3).
- **Adriel:** unassigned in `docs/tasks.md`; assign explicitly in T0.1.
