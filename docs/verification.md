# Verification and release evidence

The release combines OpenAI-compatible text generation, an operator dashboard, and a reproducible model-routing study. The app runs with CPU-only inference, a separate GPU inference service, or a hosted endpoint. The checked-in Docker Compose stack includes PostgreSQL and an optional Ollama service.

See the [production hardening review](production-hardening-review.md) for the follow-up fixes and verification against the Streamlit and workspace changes.

## Checks completed

| Check | Observed result |
| --- | --- |
| Automated tests with PostgreSQL 17 | 27 passed with UI dependencies installed. The selector and execution controller passed the 70% combined coverage gate. |
| Concurrent ledger and settlement | Two independent connection pools made 14 concurrent reservation requests against a 1,500-micro budget. Exactly six 250-micro reservations succeeded. An aged attempt accepted one of two simultaneous settlements. |
| Failure handling | A simulated upstream 503 kept its reservation. A second deployment completed when the request cap admitted both attempts. The tighter cap prevented fallback. Over-reservation settlement froze further admissions. |
| Container and Compose | Non-root image built from the lockfile. A running Compose stack sent a request to a local mock, settled exactly 27 USD micros, exposed a redacted operator decision, and retained the ledger through a container replacement. |
| Local language model | `llama.cpp b13710` served Qwen2.5-0.5B-Instruct Q4_K_M from a verified GGUF file. A local-only request answered “The capital of Nigeria is Abuja.” PostgreSQL recorded 39 prompt tokens, 9 generated tokens and 7 USD micros at the trial tariff, with no outstanding reservation. |
| Paired local benchmark | 10 of 10 measurement pairs matched with Qwen2.5 on CPU. Routing preview p95 was 11.5 ms. Paired full-request variation was much larger, so the run does not establish a production latency objective. |
| Streamlit and React | Chromium checked the playground, React candidate sorting and filtering, fixture completion, operator sign-in, and mobile layout. Streamlit AppTest covered workspace setup and key issue and revocation. |
| Developer workspaces | PostgreSQL integration verified separate provider credentials, task-specific eligibility, fallback from OpenAI-format transport to the Anthropic adapter, budget rollback, credential encryption, and immediate key revocation and management-key rotation. Provider transport for this scenario used fixtures. |
| Adaptive routing | Tests verify a cheaper tier for routine work, a higher-evidence option for a complex prompt, and a cheaper feasible route when a hard cap rules out the stronger option. Benchmark IDs must match exactly. |
| Offline pipeline | RouterBench downloaded and normalized 36,497 aligned examples. Held-out replay compared 5,473 prompts; the hybrid was cheaper and missed the quality target. See the results and exact setup in the evaluation guide. |
| Standalone demo | Health, completion, and operator metrics worked through a live gateway and the built container. |

## Proposal traceability

| Proposal area | Implementation and evidence |
| --- | --- |
| FR-01–02 Gateway and authentication | `app/api/gateway.py`, API tests for auth, body limits and errors |
| FR-03–09 Registry, analysis and selection | `app/config.py`, `app/routing/selector.py`, `routing_model.py`, registry and ranking tests, route preview |
| FR-10 Budget | `app/storage/ledger.py`, PostgreSQL concurrency, unresolved charge and freeze tests |
| FR-11–14 Serving and resilience | `app/adapters/openai.py`, `app/execution`, real local inference and injected provider failures |
| FR-15–17 Audit, evaluation and operations | Operator API and dashboard, `scripts/datasets.py`, `scripts/train.py`, `scripts/replay.py`, privacy and suitability tests |
| FR-18 Deployment | Docker Compose, least-privilege PostgreSQL bootstrap, deployment guide and CI smoke |
| NFR-01–02 Quality and cost | Exploratory replay against validation-selected fixed and cheaper baselines, with cost and quality reported together |
| NFR-03–06 Timing, reliability and calibration | Paired benchmark command, storage and fault tests, replay Brier score. Production latency and fallback-rate objectives require a representative live workload. |
| NFR-07–10 Privacy, maintainability, reproducibility and usability | Redaction, auth and contract tests, frozen dataset and artifact hashes, coverage gate and manual browser walkthrough |

## Before accepting production traffic

The [Windows real-model report](local-model-capacity.md) adds measurements for Qwen 2.5 VL 3B and Gemma 4 E4B on an RTX 4070 Laptop GPU, plus a separate hosted Alibaba smoke test. It records the workload, observed capacity, and limits of that evidence.

Run the deployment checks with real credentials, pinned provider IDs, serving limits, known tariffs, TLS, and provider-side caps. Use your expected traffic mix and sample size to establish a capacity target and health/deadline rules. Run a staged failure pilot and verify external provider invoices against the ledger. The paid hosted API and 3070 performance were unmeasured in this implementation. Confirm the selected learned or task policy on data from the actual model pool. Review the data terms before redistributing benchmark inputs or artifacts. The checked-in examples use illustrative priors and rates.

This implementation uses a text-only non-streaming contract, shared and workspace-specific spend caps, and per-worker health. Deployment readiness checks PostgreSQL. Verify serving health with a periodic real completion in your staging or production monitoring.
