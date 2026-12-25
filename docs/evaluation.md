# Training and evaluating the router

The gateway starts with the operator’s configured quality scores. A suitability artifact adds a scored prediction for each covered deployment from the request text. The runtime keeps capability, location, context, estimated cost, and deadline checks in the gateway regardless of how quality scores are produced.

The [live Auto routing pilot](live-auto-evaluation.md) compares Auto using operator priors, Budget, and two fixed GGUF models on a frozen MMLU and BIG-Bench Hard sample. It also checks the implementation and available evidence against the defence proposal.

The [trained routing evaluation](trained-routing-evaluation.md) fits the suitability artifact on matched Qwen and Gemma answers, tests it on a separate holdout, and compares it with the native Nemotron decision model.

The [calibration evaluation](calibration-evaluation.md) tests whether measured scores let Auto choose the cheapest adequate model.

## Train and replay the synthetic fixture

Run from the repository root with Python 3.12. Fitting and replay use the standard library and run on a CPU.

```sh
python -m scripts.datasets fixture
python -m scripts.train --dataset data/demo.jsonl --output-dir artifacts/demo
python -m scripts.replay --dataset data/demo.jsonl --run-dir artifacts/demo
```

The fixture has 600 generated texts with simulated costs, times and outcomes across three deployment IDs. It exercises the workflow and can produce deliberately poor routing results. Use the resulting report to inspect the output format.

| File in the run directory | Purpose |
| --- | --- |
| `predictor.json` | Versioned hybrid suitability artifact for serving or replay |
| `lightweight.json` | Learned lexical and task predictor with similarity weighting disabled |
| `no-task.json` | Learned lexical predictor with explicit task and length features removed |
| `no-embeddings.json` | Learned task and length predictor without hashed lexical vectors |
| `run.json` | Dataset and artifact hashes, split membership, model pool, baseline and frozen policy parameters |
| `report.json` | Held-out quality, cost, recorded latency, refusals, calibration and paired quality deltas |

## Prepare scored data

### RouterBench

The downloader verifies the file length and SHA-256 against the pinned official Hugging Face revision. The 0-shot release is about 100 MB. The underlying datasets may carry distinct terms. Record the permission and purpose for each dataset before using it for study results or redistributing derived artifacts. [RouterBench release](https://huggingface.co/datasets/withmartian/routerbench) · [RouterBench paper](https://arxiv.org/abs/2403.12031)

```sh
python -m scripts.datasets download routerbench
uv run --with pandas==2.2.3 python -m scripts.datasets inspect routerbench \
  --input data/routerbench_0shot.pkl --allow-pinned-pickle
uv run --with pandas==2.2.3 python -m scripts.datasets normalize routerbench \
  --input data/routerbench_0shot.pkl --allow-pinned-pickle \
  --model mistralai/mistral-7b-chat=small \
  --model mistralai/mixtral-8x7b-chat=medium \
  --model gpt-4-1106-preview=large \
  --output data/routerbench.jsonl
```

The official release uses Python pickle, which can execute code when loaded. The converter requires explicit opt-in and accepts only the pinned checksum. Review the release before loading and use an environment without production credentials. The pandas version is pinned for this import. The model names above refer to historical evaluation runs, so the example is for replay and its artifact applies only to matching deployments.

### LLMRouterBench

The pinned archive is about 1.28 GB. The importer reads regular result JSON members without extracting paths onto disk. Use `inspect` to identify model IDs, datasets, splits, and result members. Supply two or more models with common outcomes for the same prompts. If competing runs duplicate a model outcome, choose the exact archive members for the runs you want with repeated `--member` flags. Record the source terms for both the benchmark’s original contributions and incorporated third-party material. [LLMRouterBench release](https://huggingface.co/datasets/NPULH/LLMRouterBench) · [LLMRouterBench paper](https://doi.org/10.18653/v1/2026.findings-acl.1881)

```sh
python -m scripts.datasets download llmrouterbench
python -m scripts.datasets inspect llmrouterbench \
  --input data/bench-release.tar.gz > data/llmrouterbench-inventory.json
python -m scripts.datasets normalize llmrouterbench \
  --input data/bench-release.tar.gz \
  --model 'SOURCE_MODEL_A=small' --model 'SOURCE_MODEL_B=large' \
  --output data/llmrouterbench.jsonl
```

Replace the placeholder source model IDs with values from the inventory. Archive scans can take several minutes. Incomplete, duplicate or conflicting prompts are excluded and counted in the normalization manifest. Pick a common input, label and cost basis before comparing routes. A historical API model and a quantized local checkpoint produce distinct observations.

### Team-scored data and private benchmarks

Create one UTF-8 JSON object per line, with an identical outcome pool on every row. Use model IDs that exactly match the deployment IDs in your gateway registry. Benchmark prompts and results should be explicitly approved for training. The gateway’s runtime audit stores minimized event data for operations.

```json
{"id":"pilot:string-task-009","group":"pilot:string-task-family-4","family":"extraction","prompt":"Extract the words apple and banana from the list.","outcomes":{"local-small":{"score":1,"cost_usd_micros":35,"latency_ms":80},"hosted-strong":{"score":1,"cost_usd_micros":180,"latency_ms":140}}}
```

- `id` is a stable unique sample ID. `group` puts related prompts, variants and near-duplicates into a single partition. For data merged from different releases, set the same group on semantically related rows. Exact case- and whitespace-normalized prompt duplicates are grouped automatically.
- `family` identifies the dataset or task family used for macro-metrics. The predictor’s task classification comes from the prompt, independent of this label.
- `score` is the native evaluation score on a common 0–1 scale. Choose a shared pass threshold before fitting, or normalize source-specific pass definitions at ingestion and record that choice.
- `cost_usd_micros` uses a millionth of a dollar as the unit. Record the cost basis, including allocated energy and hardware costs if those belong in the local estimate. Unknown cost is an incomplete outcome.
- `latency_ms` is optional. Use JSON `null` for unknown time and keep the source’s measurement scope consistent across models. Deadline replay requires complete training latency and reports unknown held-out latency when it occurs.

Keep raw prompts, downloaded data, manifests with prompt-derived IDs, and trained artifacts private if their data terms require it. The artifact stores numerical parameters and hashed training vectors. Hashing makes lexical features compact and deterministic and can preserve information about the source text.

## Fit and freeze a held-out study

```sh
python -m scripts.train --dataset data/routerbench.jsonl \
  --output-dir artifacts/routerbench --seed 42 --pass-score 0.5 --quality-floor 0.6
python -m scripts.replay --dataset data/routerbench.jsonl \
  --run-dir artifacts/routerbench --bootstrap 1000
```

Freeze the model identities, score definition, policy, seed, split manifest, and statistical protocol before running the second command. Place prompts known to share a common source or template in the same group. Save the normalization manifest with the run. Repeat experiments into separate output directories to retain the artifacts of each frozen run. RouterBench’s release contains cost labels and provides no usable latency, so use a controlled live pilot for the deadline comparison.

For a fresh study, `--tune-floor` lets training choose a floor from the validation partition before replay. It minimizes recorded validation cost per completion among thresholds that stay within `--max-validation-quality-drop` of the fixed validation reference. The default allowed drop is 0.02. The chosen floor and full sweep are recorded in `run.json`. A run fails explicitly when the sweep finds no threshold within the margin. Freeze the selected floor before looking at test outcomes, and use new held-out data for a confirmatory study after exploratory tuning.

The split assigns 70% of groups to training, 15% to validation, and 15% to test, subject to rounding. Grouping first prevents matching normalized texts and operator-tagged near duplicates from crossing partitions. Minimize domain imbalance by checking coverage before fitting and report dropped groups or sparse families in the protocol.

The predictor runs a small logistic classifier per deployment. It uses bounded word and bigram hashing plus task and length signals. At runtime the classifier may blend with aligned outcomes from up to 384 similar prompt vectors drawn only from training. Validation selects the blend weight and calibrates pass probabilities. A zero learned similarity weight is a valid result. The blend is shared across deployments and the coarse task classifier is English-centric. Compute and memory remain bounded with the full index. Suitability requires aligned deployment outcomes, and the registry supplies explicit scores for deployments outside the artifact.

Replay uses the same test cases for every arm. It compares each fixed model, cheapest eligible selection, a task-based rule, learned selection, the hybrid, adaptive Auto with learned or task-only estimates, component ablations and a quality–cost utility arm. The fixed reference is selected by validation macro-quality. The utility arm uses a fixed cost weight of 0.25. Set `--cost-cap-usd-micros` and `--deadline-ms` when the study calls for those replay constraint checks. Candidate eligibility for these flags uses training medians. Replay records quality-floor refusals and differences between estimates and held-out cost or latency. The cheapest and fixed baselines bypass the predicted quality floor by design.

Quality is averaged equally across test families, with refused requests scored as zero. The report also records per-family quality, coverage, passing completions and spend per offered, completed and passing request. The paired confidence interval resamples whole prompt groups. The lower bound is withheld if too many draws omit a test family. Inspect the per-family test counts before interpreting a missing or wide bound. Calibration compares Brier scores and probability bins for aligned held-out outcomes, including a training-prior baseline.

Replay prices the single chosen generation from recorded dataset cost. Separate live measurements are required for gateway compute, retries, unresolved charges, provider latency, load and failure recovery. The proposal’s noninferiority target is a lower bound above −0.02 for hybrid versus the validation-selected fixed reference. Its cost target is at least 20% lower spending per completed request, with completion and measured operational costs included in the final interpretation.

### Load a validated artifact

Set `ROUTER_MODEL_ARTIFACT` to the path of the approved `predictor.json`. For containers, mount it read-only and set the environment variable to its container path. Use the same deployment IDs and exact model revisions, modalities, prompting conventions, and quantization as the evidence. Compare the artifact’s observed operating point to your chosen quality floor and deploy with the policy appropriate for your traffic. Restart workers to load a new revision. The gateway includes the artifact hash in the policy revision used in routing audit records.

## Paired live measurements

Set up one deployment with a pinned model, a healthy upstream and adequate budget. Configure the gateway and direct client to reach the same inference engine. Record the hardware, model file or version, and environment before the comparison. The paired harness runs a fixed set of synthetic English prompts, alternates the direct and gateway call order, and records timing, status, available token counts, and gateway request IDs. The default accepts loopback endpoints. An explicit `--allow-remote` permits HTTPS endpoints.

```sh
# Example for a local OpenAI-compatible engine and estimated compute cost.
uv run --locked python -m scripts.bench_gateway \
  --gateway http://127.0.0.1:8000 --direct http://127.0.0.1:11434 \
  --deployment ollama-small --provider-model qwen2.5:3b \
  --local-only --pairs 30 --warmup 3 \
  --router-cap-micros 1000 --direct-cap-micros 1000 --total-cap-micros 66000
```

Use a positive router cap if your registry applies a nonzero local cost. The gateway enforces the request cap and uses its shared ledger budget. For a paid comparison, set a provider-side limit for direct calls, export `DIRECT_API_KEY` if the direct server needs it, and specify a conservative `--direct-cap-micros` per attempt. The harness rejects a run when the declared direct and gateway caps across all pairs and warmups exceed the total. The direct estimate is a planning value, and the provider controls billing independently. The gateway uses its own credential. Use isolated trial credentials so other traffic cannot consume the trial budget.

The harness leaves unsuccessful or mismatched pairs in the report. It measures both deployment round-trips and the routing-only preview endpoint. The matched signed difference estimates gateway overhead, with variation from the provider and network. The preview measures a route decision over HTTP without inference, reservation, or generation. Compare its p95 and the paired distribution with the 100 ms proposal target, and report path, inference timings and failures separately. Non-streaming completions expose completed-response time. Time to first generated token needs inference-side telemetry. Run the API and ledger integration tests for deterministic failure and concurrency evidence and rerun a controlled pilot before committing to a service objective.

## Verification and exploratory replay

The pinned RouterBench 0-shot file passed size and SHA-256 verification. The importer produced 36,497 aligned prompts using the three-model pool above. With seed 42, three epochs, a 128-entry index, a 0.6 quality floor and 200 bootstrap draws, 5,473 prompts were held out.

| Arm | Held-out macro quality | Recorded USD per completion | Refusals |
| --- | ---: | ---: | ---: |
| Validation-selected fixed model | 0.7040 | 0.003348 | 0 |
| Task rule | 0.7038 | 0.003318 | 0 |
| Hybrid | 0.6314 | 0.001377 | 52 |
| Task and length without embeddings | 0.6911 | 0.003051 | 0 |
| Auto, adaptive with learned scores | 0.6754 | 0.001845 | 52 |
| Auto, adaptive with task scores | 0.7038 | 0.003318 | 0 |

Hybrid Brier score was 0.1860 versus 0.1959 for the constant training prior. The hybrid reduced recorded cost by 58.9% per completion with a 7.3 percentage-point macro-quality loss. The result misses the proposed quality margin. Rare test families left only 14 of 200 bootstrap draws complete, so a confidence lower bound was unavailable. This observed trade-off makes the simpler rule a good comparison point for the project defence and motivates testing stricter floors on validation data. The exploratory run used historical models and benchmark prices. Production gains require matched evidence for the deployed pool.

The synthetic replay and its repeatability, grouping and validation tests passed. The paired harness matched eight measured pairs between the demo gateway and a stubbed direct provider. LLMRouterBench has a pinned importer and the full archive remains to be exercised. Use the actual model engine and provider limits to obtain deployment measurements.

A second paired smoke used Qwen2.5-0.5B-Instruct Q4_K_M in llama.cpp on the Cloud CPU, with PostgreSQL accounting through the gateway. All 10 measured pairs matched after two warmups. Preview round-trip p95 was 11.5 ms. Paired gateway-minus-direct round-trip median was 66.1 ms, and p95 was 1,953.1 ms. Generation variance dominated the small sample, so the measured preview supports a low routing-only overhead in this setup and the full paired run does not establish the 100 ms service target.

The adaptive learned arm used the live difficulty and ranking rules with the same frozen data split and fixed 0.6 hard floor. Its recorded cost per completion fell 44.9% versus the fixed model and macro quality fell 2.86 percentage points, a smaller quality loss than the original hybrid and still outside the proposal's two-point margin. The task-based Auto arm kept macro quality near the fixed reference and saved about 0.9% under these historical prices. This post-hoc replay is exploratory. A new benchmark split and scores for the production model revisions are required for a confirmatory claim.
