# Local model handoff addendum

This document supplements [`local-model-handoff.md`](local-model-handoff.md). The original handoff is the baseline record and was not modified for this addendum. This file records the later calibration work and the items that were still pending when execution was stopped.

## Session model

Model used for this session: **Codex (GPT-6)**.

## Newly implemented workspace calibration

The router now has a manager-initiated calibration path for a newly connected provider. Calibration measures a provider with labelled, task-specific cases and stores the measured result on that workspace connection.

- `app/calibration.py` defines the bounded calibration contract and execution service.
- `PUT /manage/providers/{id}/calibrations/{run_id}` starts or resumes an idempotent calibration run.
- `GET /manage/providers/{id}/calibrations/{run_id}` reads its status and result.
- Only the workspace management credential can start or read a calibration.
- A run accepts 4–16 distinct prompt/answer cases, one inferred task type, a strict output-token limit, and an explicit maximum cost cap.
- The service rejects mixed tasks, duplicate prompts, context-limit violations, and worst-case reservations above either the caller cap or the gateway request limit before dispatching an upstream request.
- One active run is allowed per workspace. Expired runs are marked interrupted, and a caller-supplied run ID is idempotent. Reusing that ID with different deployment or input data is rejected.
- Each probe is pinned to the selected deployment, uses the normal router adapter, ledger, timeout, and audit path, and is limited to one attempt. Calibration traffic therefore exercises the same provider path as production traffic while preventing fallback from hiding a weak connection.
- The connection has a revision token. Replacing or deleting a provider invalidates the in-flight calibration and clears its measured profile. A result cannot be written back to a changed connection.
- A successful score is exact-match accuracy for a stopped completion with reported usage. The stored profile contains sample count, correct count, score, task, run ID, and measured cost information. Provider credentials and prompts are not returned in the status response.

## Routing behavior after calibration

`app/routing/selector.py` and `app/execution/service.py` now accept workspace calibration evidence. When a quality floor is requested, calibrated task scores are used as the provider's measured quality evidence. The selector can therefore reject a calibrated connection below the floor and choose the cheapest calibrated connection that meets it. `Budget` remains a cost-first control and continues to choose the cheapest eligible connection without treating the calibration score as a promise of quality.

The workspace overview now exposes calibration profiles, and the Streamlit management console has a Connections calibration panel. The panel accepts labelled JSON cases, output and cost limits, starts a run, and polls its status.

## Database and isolation changes

The workspace provider schema now stores:

- a `connection_revision` UUID for stale-result protection;
- a `calibration` JSON profile per connection;
- a `router_workspace_calibration` run table with workspace, deployment, intent digest, status, lease expiry, and result.

The active-run uniqueness rule is workspace-scoped. Workspace reads, calibration runs, provider replacement, and calibration evidence stay isolated between workspaces.

## Verification already completed

After the calibration implementation, the full test suite passed **42 tests** in the disposable PostgreSQL run used for this work. The added acceptance coverage exercised:

- management-key authorization;
- rejection before dispatch when the cost cap is too small;
- idempotent run and status reads;
- workspace isolation;
- measured score persistence;
- calibrated Auto choosing an adequate cheaper connection;
- Budget choosing the cheapest connection;
- clearing a profile when a connection is replaced;
- stale in-flight calibration failure;
- request ledger settlement and zero remaining reservations.

No tests, stress runs, browser checks, or external calls were executed while creating this addendum. The result above is the previously recorded run, not a new verification performed in this session.

## Work started but not recorded as a result

Two follow-up activities had been started before execution was stopped:

1. A real-model calibration comparison was launched with the local Qwen and Gemma GGUFs. It was intended to compare calibrated Auto with Budget on labelled general, mathematics, and reasoning cases, including accuracy, cost, and latency on a held-out set. A final result was not recorded in the handoff available to this session. Do not treat this as evidence of a completed comparison or infer an accuracy, cost, or latency result from it.
2. An independent OpenCode review was started against the calibration implementation and its selector, workspace, schema, and execution callers. No final review response was available when execution stopped. There is therefore no independent approval claim in this addendum.

The temporary calibration experiment and review outputs, if still present, should be treated as scratch evidence until their completion status, inputs, and hashes are checked in a future authorized session. No credentials are recorded here.

## Recommended continuation

The next session should read both this addendum and the original handoff, then establish the current branch and worktree state before touching anything. The next evidence-producing steps are:

1. Resolve the status of the pending real-model calibration comparison and preserve its raw result, split, model identifiers, and cost assumptions.
2. Obtain the final OpenCode review response and address any findings before claiming the calibration path is production-ready.
3. If a new evaluation is required, keep calibration and held-out prompts disjoint, use task-homogeneous labelled cases, and report accuracy, cost, latency, and failures for Auto, Budget, and both fixed-model controls.
4. Re-run the full suite and the relevant Windows/Chrome checks only with explicit authorization to execute them.

## Update, 26 December 2026 (Claude, Sonnet 5.6)

Branch `claude/calibration-finish`, built from `codex/production-router` at `3ae98ed`. The uncommitted work described above is now committed there in small pieces. `git log 3ae98ed..` is the change list.

**Checked**

- The 42-test claim held. The suite now has 59 tests, all passing on Windows with PostgreSQL 17.
- The "pending" real-model comparison had finished. Auto at floor 0.6 refused all 36 held-out requests because no model reached it.
- The pending OpenCode review never produced a verdict. It is still not an independent approval.
- The console was exercised in a browser against real Alibaba models: connect, calibrate, preview, send.

**Changed**

- Fixed calibration scoring, which rejected `(B)` for `B`.
- Added the `alibaba` workspace provider.
- Fixed clipped budget figures and buttons, and the route table's labels and wrapping.
- Added `scripts/eval_calibration.py` and the [calibration evaluation](calibration-evaluation.md).

**Open**

- Calibrated Auto has not beaten Budget. See the evaluation for why and what to try.
- Consider replacing Streamlit with a plain page served by the gateway. The UI image is 716 MB against 242 MB for the gateway, mostly pandas, pyarrow and numpy.
- PostgreSQL stays. A SQLite ledger could be a later single-machine option. No vector database is needed, since nothing stores vectors.
- The OpenCode test key has no free allowance left.
- Rebuild the route inspector after pulling: `npm run build` in `frontend/`.
