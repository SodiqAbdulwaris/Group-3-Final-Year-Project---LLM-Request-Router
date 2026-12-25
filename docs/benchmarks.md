# Public benchmark priors

The router ships with a small snapshot from the Hugging Face Open LLM Leaderboard v2. It uses public task-level scores as routing evidence for exact model IDs. The request still has to pass privacy, capabilities, context size, health, budget and deadline checks. The gateway loads the file at startup and performs no benchmark downloads on the request path.

The built-in catalog supplies three raw scores per model. MMLU-PRO provides a broad knowledge and reasoning signal for general prompts, MATH Level 5 supplies a math prior, and BIG-Bench Hard supplies a reasoning prior. The scores use the leaderboard's native 0–1 scale and are aggregate results. Treat them as coarse evidence about a task family. For a probability of success on a particular prompt, train and validate a predictor on outcomes from the deployments you use. [Pinned leaderboard table](https://huggingface.co/datasets/open-llm-leaderboard/contents/tree/9c09a7cae43334062a82cb164f2ef255013dafa2) · [Evaluation guide](evaluation.md)

| Exact model ID | Precision | General, MMLU-PRO | Math, MATH Level 5 | Reasoning, BBH |
| --- | --- | ---: | ---: | ---: |
| `Qwen/Qwen2.5-1.5B-Instruct` | bfloat16 | 0.2799 | 0.2205 | 0.4289 |
| `Qwen/Qwen2.5-3B-Instruct` | bfloat16 | 0.3255 | 0.3678 | 0.4693 |
| `Qwen/Qwen2.5-7B-Instruct` | bfloat16 | 0.4287 | 0.5000 | 0.5394 |

The manifest records the exact model commit, precision, source table revision and the SHA-256 hashes for the source and catalog. Use the same model checkpoint, inference precision and prompting conventions on your provider. A quantized Ollama model such as `qwen2.5:3b` needs separate local scores for that quantized deployment. The lookup uses the literal provider model ID, so similar names, different capitalization and version suffixes do not inherit the snapshot. [Built-in catalog](../app/routing/benchmark_catalog.json) · [Source and checkpoint manifest](benchmark-example-manifest.json)

## Use a catalog in the gateway

The bundled catalog is available automatically. Set `ROUTER_BENCHMARK_CATALOG` to use your own versioned JSON file. For Compose, put the file in `config/benchmark-catalog.json` and set `ROUTER_BENCHMARK_CATALOG=/config/benchmark-catalog.json` in `.env`. Restart the gateway after changing the file. The runtime pairs registry `model` with the catalog's exact model key. Registry deployment IDs remain the routing and accounting identifiers.

Routing checks for a learned score for the deployment, then a task-specific operator score, then a public benchmark for the model and task, then a configured general operator score. A deployment without evidence can still pass a zero quality floor. The route preview shows the evidence kind, score and source beside each candidate. Auto compares raw scores only within the same benchmark, metric and revision. A quick request can use a cheaper deployment up to 15 points below the best comparable result, with tighter margins for standard and complex work. Positive explicit quality floors apply to numeric evidence, so choose thresholds suitable for the score basis. A 0.65 floor can be inappropriate for a difficult benchmark with a lower raw score range.

```sh
curl http://127.0.0.1:8000/v1/route \
  -H "Authorization: Bearer $ROUTER_API_KEY" \
  -H 'Content-Type: application/json' \
  -H 'X-Router-Mode: auto' \
  -d '{"model":"auto","messages":[{"role":"user","content":"Calculate the probability of two heads in three fair tosses."}]}'
```

## Build a catalog from Hugging Face

Install the Parquet reader only for the offline command. Both commands download and verify the pinned 1.11 MB table if `--input` is omitted. Pass `--input /path/to/train-00000-of-00001.parquet` to reuse a local copy of the same file.

```sh
uv run --with pyarrow==19.0.1 python -m scripts.benchmarks hf-inventory --contains Qwen/Qwen2.5
uv run --with pyarrow==19.0.1 python -m scripts.benchmarks hf \
  --model Qwen/Qwen2.5-1.5B-Instruct@5fee7c4ed634dc66c6e318c8ac2897b8b9154536 \
  --model Qwen/Qwen2.5-3B-Instruct@82f42baa094a9600e39ccd80d34058aeeb3abbc1 \
  --model Qwen/Qwen2.5-7B-Instruct@52e20a6f5f475e5c8f6a8ebda4ae5fa6b1ea22ac \
  --output config/benchmark-catalog.json
```

The builder requires an unflagged row for the supplied model ID, commit and precision. The default precision is `bfloat16`. Append `=EXACT_PROVIDER_ID` to a selection only when you have verified that provider alias serves the same weights and precision. The adjacent manifest preserves the mapping. Retain it with the catalog. The builder imports each metric independently and skips missing scores.

## Build classic MMLU, GSM8K and MBPP priors

Download and normalize the pinned RouterBench 0-shot release with the instructions in the evaluation guide. Pass the resulting JSONL and its adjacent normalization manifest to the builder. It independently aggregates classic MMLU subject rows for general, GSM8K rows for math, and MBPP rows for code using a sample-weighted mean. It records the sample count, metric and pinned source on each score. The resulting catalog keys use the original evaluated provider model IDs, even when the replay used different deployment aliases. The release measures historical models. [RouterBench preparation](evaluation.md#routerbench)

```sh
python -m scripts.benchmarks routerbench \
  --dataset data/routerbench.jsonl \
  --output config/routerbench-priors.json
```

## Add other benchmark sources or local results

Export one row per exact model and task. Supply a score in the 0–1 native metric scale, a source, benchmark name, revision and metric. The optional `sample_count` is the number of scored items. The task names are `general`, `code`, `math`, `reasoning`, `writing`, `summarization` and `extraction`. This example shows the CSV shape for a hypothetical team-run local evaluation.

```csv
model_id,task,score,source,benchmark,revision,metric,sample_count
local-engine:quantized-build-01,code,0.57,Team evaluation report,MBPP local Q4 protocol,2026-01-15,pass@1,200
```

Use a consistent evaluation protocol for deployments you compare. MMLU and MMLU-PRO have different questions and scoring conditions. GSM8K and MATH Level 5 have different difficulty and scoring, and small private samples also differ from public tests. Preserve the benchmark and metric names so distinct score scales remain identifiable. The merge command rejects a duplicate model and task pair and asks you to choose which evidence to retain by exporting a catalog with a single entry for that pair.

```sh
python -m scripts.benchmarks csv \
  --input data/local-benchmark-results.csv --output config/local-priors.json
python -m scripts.benchmarks merge \
  --input app/routing/benchmark_catalog.json --input config/local-priors.json \
  --output config/benchmark-catalog.json
```
