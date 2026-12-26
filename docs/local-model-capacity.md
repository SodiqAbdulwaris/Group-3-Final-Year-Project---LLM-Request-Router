# Real local model capacity on Windows

The gateway completed **256 of 256 requests at 64 concurrent** in two runs with Qwen 2.5 VL 3B after tuning the test client's idle connections. Gemma 4 E4B completed **128 of 128 at 32 concurrent**. The starting profiles for short interactive requests on this laptop are **16 slots for Qwen** and **24 for Gemma** when serving either model alone. In longer runs, the final short-answer profiles delivered 1.80 s and 3.49 s p95, respectively.

The [handoff](local-model-handoff.md) lists the artifacts, branch state, and commands for continuing in another session.

## Setup and workload

The machine ran Windows on an Intel Core i9-14900HX with 32 GiB RAM and an NVIDIA RTX 4070 Laptop GPU with 8 GiB VRAM. LM Studio's bundled llama.cpp CUDA 12 server (backend 2.90.0, commit `63cce87`) used GPU offload, flash attention, six CPU threads, and 1,024 context tokens per slot. The gateway ran as one native Uvicorn process with PostgreSQL 17 in Docker Desktop. The two GGUFs were `Qwen2.5-VL-3B-Instruct-Q4_K_M.gguf` (1.80 GiB) and `gemma-4-E4B-it-Q4_K_M.gguf` (4.97 GiB).

The paired runs warmed the model and compared loopback inference through the gateway against direct inference on the same model process. The closed-loop client used pools of up to eight concurrent lanes and issued one non-streaming text request per lane at a time. Four short synthetic prompts asked for several sentences. Typical tokenized input was 43–46 tokens, and the median output reached the 64-token cap. Temperature was zero. Throughput includes the wall time of the whole stage and counts generated output tokens from completed requests. p95 is the full client round trip for successful responses.

## Before and after

The first profiles used eight slots and matching gateway deployment caps. The tuned profiles increased both numbers together, keeping the context budget per slot and the output workload fixed. All returned completions in the table had nonempty text and token usage.

| Model | Configured slots | Offered concurrency | Gateway completions | Gateway p95 | Gateway output tok/s | Direct p95 | Direct output tok/s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Qwen 3B | 8 | 8 | 32/32 | 1.39 s | 385 | 1.36 s | 411 |
| Qwen 3B | 16 | 16 | 64/64 | 2.44 s | 543 | 2.22 s | 603 |
| Qwen 3B | 32 | 32 | 128/128 | 4.50 s | 619 | 3.80 s | 690 |
| Qwen 3B | 64 | 48 | 96/96 | 5.88 s | 540 | 7.47 s | 413 |
| Qwen 3B | 64 | 64 | 253/256 | 8.97 s | 682 | 8.55 s | 705 |
| Qwen 3B, 2-second client idle expiry | 64 | 64 | 256/256 | 7.09 s | 707 | — | — |
| Gemma E4B | 8 | 8 | 32/32 | 1.95 s | 275 | 1.96 s | 283 |
| Gemma E4B | 24 | 24 | 96/96 | 3.61 s | 447 | 3.43 s | 468 |
| Gemma E4B | 32 | 32 | 128/128 | 4.66 s | 471 | 4.12 s | 528 |

At double the tuned cap, Qwen's 16-slot profile completed 16 of 64 requests and returned 48 `503 deployment_unavailable` responses. Gemma's 24-slot profile completed 24 of 96 and returned 72 of the same `503`. Both profiles accepted new requests after saturation. Across each full single-model run, the ledger charged exactly the configured test tariff for the returned token counts and cleared all reservations. These charges are simulated local accounting.

The shipped stress runner also ran longer stages with four repeated prompts. Prompt-cache reuse was visible in the engine logs, so these trials describe a warm workload. All successful calls included token usage, and the ledger cleared all reservations after overload and recovery.

| Model and slots | Concurrent | Completions | Stage time | p95 | Completed req/s | Output tok/s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Qwen 3B, 16 | 16 | 1,024/1,024 | 108.20 s | 1.80 s | 9.46 | 594 |
| Gemma E4B, 24 | 24 | 512/512 | 69.88 s | 3.26 s | 7.33 | 469 |
| Gemma E4B, 24, reasoning off | 24 | 512/512 | 72.71 s | 3.49 s | 7.04 | 451 |
| Qwen 3B, 64 | 64 | 256/256 | 18.60 s | 4.98 s | 13.77 | 863 |

## What limited throughput and what changed

- **The eight-slot cap rejected work the GPU could serve.** At 16 offered concurrency, both eight-slot profiles completed eight requests and rejected 24 out of 32. With matched model and gateway caps, Qwen reached 32 fully admitted concurrent requests and Gemma reached 32. The [Qwen registry example](../examples/llama-local.json) ships the lower-latency 16-slot profile. It keeps one gateway worker's cap aligned with the model's slots so excess requests fail before dispatch.
- **Model throughput and latency varied with batch occupancy.** Qwen's 16-request confirmation reached 2.44 s p95 on a 16-slot process and 7.78 s on a 32-slot process. Direct calls on the 32-slot process also rose to 6.83 s p95. Gemma's 24-slot process showed a similar slowdown at partial occupancy in one confirmation. For Qwen at the 16-slot setting, provider call p95 was 2.42 s, inside an ASGI p95 of 2.43 s. Reserve, settle, and audit p95 were 19 ms, 20 ms, and 11 ms. For Gemma at 32 slots, those values were 4.40 s provider, 4.51 s ASGI, and 37 ms, 38 ms, and 19 ms respectively. These are independent phase percentiles. The measured serving improvement came from tuning the engine and admission settings.
- **The widest profile exposed a client keep-alive problem.** Two 256-request confirmations following overload completed 253 and 254 requests with the client's five-second idle expiry. Uvicorn also used a five-second idle timeout. The losses occurred before the gateway recorded an attempt. A repeat with a two-second client idle expiry completed all 256 at 7.09 s p95 and 707 output tok/s. This result is consistent with a race reusing a connection at the server's idle timeout. The load runner now uses the shorter expiry and reports it. Its own post-overload repeat also completed 256/256, using a warmer repeated-prompt workload. The 64-slot profile traded latency for throughput.
- **The stress runner needed model-aware measurements.** It now accepts repeatable prompts, an output cap, and temperature, and reports completions by model, coverage of completion usage, and output tokens per second. OpenCode's independent reviews found that an empty choice, blank text, or a filtered response with partial text could pass the success check. The runner now reports empty and filtered completions separately and excludes them from throughput and successful latency. Regression tests cover these responses, the default request body, and overload counts. The runner counts `503 deployment_unavailable` separately from transport errors. That status can also indicate an unavailable backend, so the capacity runs checked recovery, the model circuit, and the ledger before attributing the observed `503`s to saturation.

## Both models on the same GPU

With eight slots per model, an alternating mix of cost-capped Qwen requests and quality-floor Gemma requests completed 32/32 at eight offered concurrency, with 5.38 s p95 and 169 aggregate output tok/s. At 16 offered concurrency, 41/64 completed and 23 received `503 deployment_unavailable`. At 24 offered concurrency, 16/48 completed and 32 received the same `503`. When the same request lanes serve both models, faster requests free their lanes sooner and the next request may target a model whose slots are already full. The two caps together are a maximum on active inference, while the outcome of a mixed stream depends on how its traffic is distributed.

With the client reserving exactly eight lanes for each model, **both 128-request repetitions completed at 16 concurrent**, with **3.17–3.18 s p95** and **370–381 aggregate output tok/s**. The balanced run settled all 11,468 simulated micros and cleared every reservation. This result depends on per-model traffic shaping.

The shipped stress CLI also completed 32/32 Qwen requests at eight concurrent while both models were loaded. Its requests used one cost cap to select Qwen. It reported 32 token-usage samples, 393 output tok/s, and 1.31 s p95.

## Does the router pick the expected model?

A real-model smoke test used the two local deployments, Qwen as the cheaper tier, and illustrative quality priors of 0.66 for Qwen and 0.94 for Gemma. For every case it checked the `/v1/route` preview, `/v1/chat/completions`, and the PostgreSQL-backed audit at `/ops/decisions/{request_id}`. The preview left balances and attempts unchanged.

| Policy and prompt | Observed decision |
| --- | --- |
| Auto, capital of France and `7 * 8` | Qwen on both, with the correct answers `Paris` and `56` |
| Auto, debug a Python square function | Gemma, with the complex request classified as code |
| Budget or Auto with a 150-micro cap, same debugging prompt | Qwen. The hard cap explicitly excluded Gemma in the capped Auto case |
| Budget with a 0.90 quality floor, capital of France | Gemma, with the correct answer `Paris` |
| Insufficient budget, unsupported output cap, impossible deadline, or unadvertised JSON mode | Four expected HTTP 409 responses, with the matching exclusion reasons and zero provider attempts |
| Local-only requests with a zero-price hosted candidate | Hosted candidate excluded for privacy. The same candidate was selected in an unrestricted Budget preview. No request was sent to it |

All ten initial policy decisions matched expectations. The 64-token debugging completions missed the expected answer `25`. Qwen returned `10`, which is the output of the original broken function, and Gemma reached the output cap while explaining the error. Direct calls reproduced both findings at 64 and 128 output tokens. Clarifying that the question asks for the **corrected** function's output made Qwen return `25` directly and through the gateway.

For short-answer Gemma serving, setting `--reasoning off` produced `25` with three completion tokens on both versions of the prompt. With default reasoning and a 320-token cap, Gemma also returned `25`, using 181 and 144 completion tokens including separately reported reasoning. The short-answer profile now explicitly disables reasoning. It completed all 512 load requests at 24 concurrent, then returned 72 expected overload responses out of 96 requests at 48 concurrent and completed all four recovery requests. Reasoning-enabled tasks need their own output budget and capacity test.

The final gateway rerun matched all 14 policy expectations, including four refusals. Gemma answered all three routed coding variants correctly after the setting change. Seven of the ten completions contained the expected answer. The three misses were Qwen's responses to the original debugging wording when Budget or a hard cap selected it. PostgreSQL recorded ten successful attempts and zero outstanding reservations. OpenCode independently reviewed the interpretation and checked that the recommended reasoning setting was scoped to short-answer serving.

These prompts check policy behavior and give examples of answer quality. Comparative quality needs more questions and aligned outcomes from both models. The [offline evaluation guide](evaluation.md) describes the existing replay workflow and its quality gate.

## Hosted compatibility

A separate gateway used the Alibaba Model Studio Singapore workspace endpoint for one `qwen-flash` chat request. It returned HTTP 200 with 15 input tokens and one output token, and the gateway recorded a completed attempt. Hosted traffic is excluded from the local results.

## Reproduce the Qwen profile

In a PowerShell terminal, point these variables at the CUDA server, its runtime DLL directory, and the model on the test machine. The llama.cpp executable in this run came from LM Studio's local backend installation.

```powershell
$env:PATH = "$cudaDllDir;$env:PATH"
& $llamaServer -m $qwenGguf --alias local-qwen-vl-3b --host 127.0.0.1 --port 18811 `
  --device CUDA0 -ngl 99 -t 6 -fa on --parallel 16 -c 16384 `
  --reasoning-budget 0 --no-webui --metrics --timeout 55
```

In another terminal at the repository root, set `ROUTER_DATABASE_URL` to a disposable PostgreSQL database. Create distinct keys of at least 32 characters in `ROUTER_API_KEY` and `ROUTER_OPERATOR_KEY`. The registry's micros-per-token values and budget are test values.

```powershell
$env:ROUTER_CONFIG = (Resolve-Path examples/llama-local.json).Path
uv run --locked uvicorn app.main:app --host 127.0.0.1 --port 18812 --no-access-log
```

In a shell with the same `ROUTER_API_KEY`, run a warmup, a confirmation, and an overload burst. The first stage here uses the same output cap as the later stages. The benchmark in the table used a separate 16-output-token warmup.

```powershell
uv run --locked python -m scripts.stress_gateway --gateway http://127.0.0.1:18812 `
  --stage 16:16 --stage 64:16 --stage 64:32 --request-cap-micros 150 `
  --output-tokens 64 --temperature 0 --timeout-seconds 48 `
  --prompt 'Write five short sentences explaining how to maintain a bicycle.' `
  --prompt 'Give five ways to run an effective study group. Explain each in one sentence.' `
  --output artifacts/qwen-local-stress.json
```

To measure Gemma by itself, set both aliases and the GGUF in the launch command and registry. For the 24-slot short-answer profile, use `--parallel 24 -c 24576`, replace `--reasoning-budget 0` with `--reasoning off`, and set registry `concurrency` to 24. Keep `context_tokens` at 1,024 and run stages at 24 offered concurrency before trying an overload burst. Gateway admission is worker-local. Divide a shared model's slot budget across API workers when using more than one.

These results cover short requests on one GPU. Longer contexts, longer generations, multimodal inference, multiple gateway replicas, and multi-hour load each need their own capacity measurements. The earlier 10-second synthetic p95 had a different cause and is documented in the [fixture stress investigation](stress-test-latency.md).
