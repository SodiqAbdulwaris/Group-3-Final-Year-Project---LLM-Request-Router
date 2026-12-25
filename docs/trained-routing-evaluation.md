# Trained routing and decision model evaluation

The validation-selected learned router tied Budget at 71/120 correct and cost 12.9% more at the test tariffs. A fixed-retrieval diagnostic reached 73/120 while costing 15.5% more than Budget. Nemotron matched Budget's choices on all 120 requests and added about 0.4 seconds of decision time at p95. These results describe this model pair and workload.

## Dataset and training

Both answer models ran all 348 development prompts, producing 696 measured outcomes with an answer-quality label, token-accounted cost, and completion time for each prompt and model pair. The fit used 242 prompts, calibration and retrieval-weight selection used 61, and an internal replay partition retained 45. The 120-question external holdout was kept out of the fitting dataset and retrieval index. The earlier 96-question routing pilot was excluded from both new partitions.

| Source | Development | External holdout | Label |
| --- | ---: | ---: | --- |
| MMLU elementary mathematics, high-school computer science, geography, and statistics | 220 | 80 | Gold option letter |
| BIG-Bench Hard three-object logical deduction | 56 | 20 | Gold option letter |
| GSM8K grade-school word problems | 72 | 20 | Gold final number |
| **Total** | **348** | **120** | |

GSM8K used its published train/test partitions. MMLU used unused rows from the published validation and test files, sampled into disjoint groups with external rows reserved first. This is a new pilot split within those files. The prior pilot's rows and exact prompts were excluded. BIG-Bench Hard held back two complete scenario templates for the external test. The frozen source revisions, bytes hashed on download, sampled IDs, and exact split hashes are in `protocol.json`. [MMLU](https://huggingface.co/datasets/cais/mmlu) · [BIG-Bench Hard](https://github.com/suzgunmirac/BIG-Bench-Hard) · [GSM8K](https://huggingface.co/datasets/openai/gsm8k)

The repo's trainer fits a calibrated logistic classifier per serving model ID using hashed text features, task and prompt length. Its hybrid can blend those predictions with outcomes from nearby development prompts. Validation selected a **zero retrieval weight** for this pool. The production entry point loaded that frozen artifact for the learned Auto arm, and the audit recorded learned evidence for all 120 external requests. A diagnostic variant with retrieval fixed at 0.20 was separately frozen and calibrated on development data to measure a nonzero blend.

## Live holdout results

The test offered the same prompts and 64-token output cap to each arm with temperature zero. The fixed baselines each ran through their own single-model gateway. Auto with priors and Budget shared a two-model registry. Learned Auto used the same eligibility rules, prices, local-only policy, single attempt, and serial scheduling. The registry's hard quality floor was zero, so the Auto difficulty target could change the ranking without introducing quality-based refusals. Full client round trips include routing, generation and accounting. Each stage used the same Qwen 2.5 VL 3B Q4_K_M and Gemma 4 E4B IT Q4_K_M checkpoints and settings as its controls. Gemma ran with reasoning off.

| Gateway arm | Correct | Accuracy | Simulated USD micros per request | Completion p95 |
| --- | ---: | ---: | ---: | ---: |
| Learned Auto, validation-selected retrieval weight 0 | 71/120 | 59.2% | 13.31 | 117.3 ms |
| Budget | 71/120 | 59.2% | 11.78 | 93.5 ms |
| Fixed Qwen, selected on development validation | 71/120 | 59.2% | 11.78 | 86.1 ms |
| Fixed Gemma | 73/120 | 60.8% | 26.29 | 1,066.2 ms |
| Auto with operator priors | 72/120 | 60.0% | 13.87 | 113.5 ms |
| Learned Auto, diagnostic fixed retrieval weight 0.20 | 73/120 | 60.8% | 13.61 | 133.7 ms |

All 600 main holdout calls completed. Empty, nonconforming, wrong and failed answers score zero. Fixed Gemma had 13 unusable answers under the required answer format and cap. The ledger reconciled all measured requests and test warmups, with zero outstanding reservations. Tariffs are illustrative local accounting, at 0.1/0.3 input/output USD micros per token for Qwen and 0.2/0.6 for Gemma. Electricity, capacity amortisation and actual hosted invoices require separate measurement.

Learned Auto routed 104 questions to Qwen and 16 to Gemma. Of 32 questions on which exactly one fixed model produced a correct answer, learned Auto chose that model 15 times, equal to Budget. The learned arm tied Budget on accuracy and cost 12.9% more. Its one-sided 95% grouped bootstrap lower bound against the validation-selected Qwen reference was −1.67 percentage points. The pilot's point estimate and interval were within the proposal's two-point quality margin against that reference, while cost moved in the opposite direction from the required 20% savings. The small held-out set and only two independent BBH templates limit the interval's scope.

The fitted predictor's Brier score was 0.2253 versus 0.2408 for a constant training prior. The no-task ablation scored 0.2165 and the no-embeddings ablation 0.2533 on the 240 aligned fixed-model outcomes. These are probability errors, where lower is better. Better calibration than a constant prior did not translate into a better routing outcome in this test.

The fixed-retrieval diagnostic matched Gemma's aggregate accuracy at 48.2% lower simulated cost per request. Against Budget and fixed Qwen it gained two correct answers, cost 15.5% more, and had higher p95 latency. Its paired lower bound against Budget was −0.83 percentage points, and its Brier score of 0.2294 was slightly worse than the validation-selected artifact. This gives a candidate trade-off to retest on fresh data. The diagnostic is a separate rerun, so its latency can also reflect run-to-run conditions. It did not change the validation selection or the working gateway defaults.

## Nemotron decision model

The named `NVIDIA-Nemotron-3.5-Decision-8B-Q8_0.gguf` was already on disk. The installed llama.cpp backend identified it as `nvidia-nemotron-decision` and served it through its native `/v1/systemone` API. A CPU-only smoke call succeeded. The full run used partial GPU offload with 24 layers and one active slot. The local file's SHA-256 is recorded in `source-snapshot.json` and differs from the public ggml-org conversion's file hash. The first policy supplied model names, capability descriptions, and prices. The second added task success estimates learned from the development fit. Both used a typed choice over the two eligible models and asked for the cheapest likely to meet the request's quality target. Both candidate orderings were used. [GGUF model card](https://huggingface.co/ggml-org/NVIDIA-Nemotron-3.5-Decision-8B-GGUF) · [System One API](https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md#post-v1systemone-typesafe-compatible-system-one-api)

| Nemotron input | Valid decisions | Answer accuracy from fixed outcomes | Answer-model cost per request | Measured decision p95 | Estimated combined p95 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Catalog only | 120/120 | 71/120 | 11.78 simulated USD micros | 408.4 ms | 476.1 ms |
| Catalog plus development profile | 120/120 | 71/120 | 11.78 simulated USD micros | 420.2 ms | 488.6 ms |

Both policies chose Qwen for all 120 prompts, exactly matching Budget's model choices. The decision calls were live. Answer accuracy and cost use the corresponding fixed Qwen outputs already measured on the same prompts. Combined latency is the percentile of the per-request sum of the decision and fixed completion timings, with the stages run separately. It therefore omits shared-GPU contention and excludes the unpriced compute cost of Nemotron itself. The two configurations tested here added work without improving the routing decisions.

## Training-data decision

Use a diverse set of tasks with reliable ground truth and have **each candidate answer the same prompts**. Store each model's outcome, price basis and latency together. For this project, public labelled benchmarks are a reproducible starting point. Add representative structured extraction, code with executable correctness tests, summarisation with a clear rubric, and consented or de-identified workspace traffic when there is a reliable scoring process. Split related prompts together and keep a separate benchmark or traffic sample for final evaluation.

RouterBench supplies historical responses, prices and scores from other model revisions. Use it for baseline replay or to source permitted prompts that can be rerun on the connected endpoints. Check overlap with MMLU and other benchmarks before merging. Synthetic prompts with mechanically verifiable outcomes can fill specific coverage gaps and test constraints. Guesses about which model should win are weak training labels. [RouterBench release](https://huggingface.co/datasets/withmartian/routerbench)

## What a newly connected workspace model changes

The current workspace path authenticates the app's gateway key, loads that workspace's registered deployments, and uses operator priors and matched benchmark evidence. The fitted predictor is attached to the experimental static registry and keyed to the two evaluated deployment IDs. A customer connecting Claude, ChatGPT, or another model creates a cold-start case for the quality estimate.

Set an explicit adequacy target for the workload. Filter privacy, capabilities, budget, deadline, and health deterministically, then use evidence to rank the remaining candidates on quality and cost. A decision model can read model descriptions and prices immediately. A small, capped calibration set can add observed task-level evidence for a new endpoint, and later scoring can update that profile. Preserve the workspace's controls and include the decision stage in latency and cost measurements.

## Reproduce or extend the experiment

The record is in `C:\Users\SODIQ\.codex\visualizations\2026\12\25\01a2acf8-babb-7043-aa67-7166930bd698\live-hybrid-evaluation`. Keep `protocol.json`, both sample plans, and `fitted/run.json` with the benchmark. The fitted artifacts are `fitted/predictor.json` for the validation-selected profile and `fitted/predictor-retrieval-020.json` for the diagnostic profile. `comparison.json` contains the grouped comparison, calibration scores, cost and timing, while the JSONL files contain per-request records.

To rerun the live study, start a fresh disposable PostgreSQL instance, set `MODEL_REVIEW_DB` to its DSN, and run the archived `run_hybrid.py` from the repository root with a fresh output directory containing copies of the three frozen plan files. Its helper points at the existing LM Studio backend and the user model directory. The archived `fit-positive-retrieval.py` and `run-positive-retrieval.py` reproduce the diagnostic. Run `nemotron_evaluate.py` after the answer-model processes have stopped, and `summarize.py` after both studies finish. The scripts import repository modules, so include the repo root on `PYTHONPATH` for the archived scripts that use them.

The repository suite passed 41 tests with disposable PostgreSQL. The experimental model and gateway listeners were closed, and the `group3-hybrid-live-pg` container was stopped after verification.
