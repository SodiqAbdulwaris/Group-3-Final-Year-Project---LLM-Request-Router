# Live Auto routing pilot and defence proposal check

Auto matched Budget at **43/64 correct**, cost **27.9% more** at the test tariffs, and took **112.1 ms p95 versus 79.7 ms**. Auto selected the uniquely correct fixed model on 7 of 14 questions where one model was right and the other was wrong. This pilot found no accuracy benefit over Budget for the tested policy and workload.

The project remains aligned with the supplied *Proposal for Defence*. Its aims in §1.3, research questions in §1.4, and evaluation plan in §3.9 call for a constrained, prompt-aware gateway and a controlled comparison against simpler policies. This pilot is part of that comparison. The main outstanding defence evidence is the held-out evaluation of the trained hybrid and its ablations on the intended model pool.

## Live results

Validation chose fixed Qwen as the reference before the test calls began. Qwen answered 27/32 validation questions correctly, versus 21/32 for Gemma. The test set reversed that ordering between the two fixed arms.

| Test arm | Correct | Accuracy | Simulated USD micros per completion | USD micros per correct answer | Completion p50 | Completion p95 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Auto | 43/64 | 67.2% | 14.67 | 21.84 | 61.2 ms | 112.1 ms |
| Budget | 43/64 | 67.2% | 11.47 | 17.07 | 55.5 ms | 79.7 ms |
| Fixed Qwen, validation reference | 42/64 | 65.6% | 11.47 | 17.48 | 59.0 ms | 79.4 ms |
| Fixed Gemma | 44/64 | 68.8% | 22.95 | 33.39 | 105.4 ms | 561.1 ms |

All 256 test calls completed and reconciled with the PostgreSQL attempt ledger. There were no unresolved reservations. Four fixed-Gemma responses reached the 32-token cap without an answer in the required format and scored zero. Budget dispatched all 64 requests to Qwen. On one geography item, the Budget call and fixed-Qwen call gave different answers even at temperature zero. The actual outputs determine each arm's score.

| Family | Auto | Budget | Fixed Qwen | Fixed Gemma | Auto sent to Gemma |
| --- | ---: | ---: | ---: | ---: | ---: |
| MMLU elementary mathematics | 4/16 | 4/16 | 4/16 | 5/16 | 0/16 |
| MMLU high-school computer science | 14/16 | 14/16 | 14/16 | 14/16 | 0/16 |
| MMLU high-school geography | 13/16 | 14/16 | 13/16 | 13/16 | 1/16 |
| BBH three-object logical deduction | 12/16 | 11/16 | 11/16 | 12/16 | 16/16 |

Auto sent all 17 prompts classified as complex to Gemma and all 47 other prompts to Qwen. Across the fixed-model results, Gemma alone got eight questions right, Qwen alone got six right, both got 36 right, and neither got 14 right. Auto switched to Gemma on two of the eight Gemma-only wins and stayed with Qwen on five of the six Qwen-only wins. Choosing perfectly from these observed fixed-model answers could have reached 50/64. That hindsight figure shows routing headroom on this sample. The difficulty rule captured a small benefit for the deduction family but missed advantages on individual items.

Against the validation-selected Qwen reference, Auto gained **1.56 percentage points** and increased simulated cost by **27.9%**. The exploratory one-sided 95% paired bootstrap lower bound was **−3.13 points**, below the proposal's −2-point margin. Resampling 4,000 times within the four fixed families treats sampled items as independent and can understate uncertainty for related question templates. This small pilot establishes neither the quality margin nor the 20% cost reduction. Auto cost 36.1% less than always serving Gemma and answered one fewer question correctly. That is a secondary comparison because Gemma was the higher scorer only after test results were known.

Auto preview took 11.8 ms p95 in a separate request. That includes HTTP and preview work. It does not isolate the proposal's routing overhead metric. The main latency comparison uses observed end-to-end completion time.

## Frozen protocol

- **Data.** The test had 64 questions, 16 each from MMLU elementary mathematics, high-school computer science, high-school geography, and BIG-Bench Hard three-object logical deduction. A separate 32-question validation sample, eight per family, selected the fixed reference on accuracy with average cost as the tie-breaker. MMLU used its published validation and test splits. BBH used disjoint rows from one source task. Neither sample was used to fit routing scores. [MMLU release and terms](https://huggingface.co/datasets/cais/mmlu) · [BIG-Bench Hard release and terms](https://github.com/suzgunmirac/BIG-Bench-Hard)
- **Sampling and prompt format.** Seed `23071` selected rows that fit the router's 1,024-token context estimate with the output cap included. The seed, row IDs, input hashes, gold labels, and policy settings were saved before any model calls. The gateway and both fixed baselines received identical zero-shot text and choices for each question. The deduction items included the task instruction “Deduce the order from the clues.” The model was asked to return only the option letter. This explicit instruction can influence the router's difficulty classification.
- **Arms.** Auto and Budget shared a two-model registry. Each fixed baseline used a separate gateway registry containing only its named model. Every arm used the same model processes, adapter, PostgreSQL accounting, `local-only` policy, one attempt, temperature zero, and a 32-token output cap. Test calls were interleaved with rotated arm order, at one outstanding completion at a time, after warmups. The local GPU served Qwen 2.5 VL 3B Q4_K_M and Gemma 4 E4B IT Q4_K_M, with Gemma's short-answer `--reasoning off` profile. See the [local serving setup](local-model-capacity.md).
- **Quality evidence.** Auto used the existing difficulty rules and illustrative operator priors of 0.66 for Qwen and 0.94 for Gemma. This implements the rule-and-prior operating mode. The historical learned artifact covers a different model pool. Budget chooses the cheapest eligible deployment, and the fixed arms use the same hard feasibility rules as the other arms.
- **Outcomes.** A response earned one point if its entire normalized answer was the correct option. The scorer accepted simple forms such as `B`, `(B)`, and `Answer: B`. Wrong answers, nonconforming text, and failed or refused requests score zero. Latency is the full client round trip for the non-streaming completion. Audit lookup and Auto preview are timed separately from completion. Costs are audited token usage at illustrative local tariffs of 0.1 input and 0.3 output USD micros per token for Qwen, and 0.2 and 0.6 for Gemma, rounded up per completed request. This is simulated accounting. The test collected no electricity, hardware depreciation, or provider invoice data.

## Proposal alignment

| Proposal commitment | Evidence and remaining work |
| --- | --- |
| Objectives 1–2 and FR-01–05, unified gateway and eligibility | The implementation exposes configurable deployments, policy checks and operator decisions. Existing gateway and PostgreSQL tests exercise controls. The proposal still calls for full requirements-to-test review and a second member's deployment run. |
| Objective 3 and FR-06–07, suitability and ablation | The repo has a lightweight predictor, bounded similarity, calibration and ablation workflow. This local pilot uses operator priors and no trained predictor for the two active GGUFs. Matched scores, separated development and test data, and live-model ablation evidence remain necessary for the hybrid claim. |
| Objective 4 and FR-08, quality, cost and latency | This pilot exercises the same questions under the four requested policies. The full proposal comparison also includes rule-based and lightweight learned comparators, and a hybrid evaluated on held-out outcomes. The hard quality floor is configurable. Auto's difficulty target is advisory and can admit the best available alternative below that target when no hard floor excludes it. The two should be described accurately at the defence. |
| Objective 5 and FR-11–14, local and hosted integration with bounded fallback | Prior evidence includes two local engines, an Alibaba smoke request, and fixture tests for fallback and reconciliation. This single-attempt pilot leaves the full failure matrix and the ≥95% eligible completion target to a separate controlled exercise. |
| Objective 6 and FR-15–18, deployment, overhead and reproducibility | Windows capacity tests and the live pilot document operational behavior. This pilot measures completion latency. The proposal's ≤100 ms p95 routing-overhead test needs matched direct and gateway observations with generation separated, plus an independent rerun. Time to first token is outside this non-streaming pilot; the proposal lists it where the serving contract supports it. |

The proposal explicitly treats a simpler baseline matching or beating the hybrid as a valid research finding. The repository's earlier RouterBench replay already found a strong cost–quality trade-off: adaptive Auto with learned scores saved 44.9% versus the validation-selected fixed model, with a 2.86 percentage-point macro-quality loss. That missed the two-point margin. The task-based arm was close to the fixed model on quality with about 0.9% cost savings. Keep that replay separate from this live GPU test. [Earlier replay results](evaluation.md#verification-and-exploratory-replay)

## Reproduce and continue

The artifact directory is `C:\Users\SODIQ\.codex\visualizations\2026\12\25\01a2acf8-babb-7043-aa67-7166930bd698\live-auto-evaluation`. It holds `benchmark-plan.json`, the completed `summary.json` and `requests.jsonl`, the three registry files, source fingerprints, and the small Python harness. The plan records pinned MMLU revision `c30699e8356da336a370243923dbaf21066bb9fe` and BBH revision `9ee07bd481feebf959a6b59d61ea57bdcf30964d`. Keep the observed runs in separate directories so each retry preserves the previous evidence.

Run the archived `evaluate.py` from the repository root with the artifact directory as its argument and `MODEL_REVIEW_DB` set to a fresh disposable PostgreSQL DSN. Its helper uses the installed LM Studio engine and local GGUF paths documented in the [handoff](local-model-handoff.md). Copy the frozen `benchmark-plan.json` into a new output directory for a repeat. `prepare.py` can reconstruct the sample using the pinned sources, Python and PyArrow. The audited run used the working tree based on `3ae98ed`; `source-snapshot.json` identifies the gateway files. A first harness attempt stopped on a nonconforming answer during validation because the grader did not handle a missing option match. The complete rerun fixed that path and kept the frozen scoring rule and dataset.

The two local checkpoints, short multiple-choice prompts, warm single-lane serving, and illustrative tariffs limit generalisation. The public questions may overlap with model training. Freeze a new study before fitting or tuning on these results. Use aligned scored outcomes from the intended three-to-four model pool to compare task rules, learned suitability, hybrid retrieval and its ablations. Keep Budget and the validation-selected fixed reference, and measure local operating costs and paired latency separately.
