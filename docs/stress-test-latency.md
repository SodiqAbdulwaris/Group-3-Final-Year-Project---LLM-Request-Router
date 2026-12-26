# Stress-test latency investigation

The earlier Windows run reported 10.31 seconds of client p95 for 512 chat requests at 256 offered concurrency. It reported 125 ms of internal router p95 across all stages, which was a different time interval and sample. The follow-up measured both ends of each request against two local gateway processes, PostgreSQL 17, and the same local provider fixture. The fixture waits 25 ms before a normal response.

## Cause

The original load client shared one HTTPX pool across both gateway replicas. In httpcore 1.0.9, adding and completing requests triggers a scan of the pool. Idle cleanup also scans the connection list while it walks idle entries. With hundreds of connections, that synchronous work delayed the client's next socket write.

In a reproduction with the same progression of 16, 40, and 256 offered concurrency, client p95 at the final stage was **5.23 s**. The interval from the beginning of the request to the first header write was **5.08 s p95**, and time inside the ASGI app was **103 ms p95**. Only **21** requests overlapped in ASGI during that particular run. A `/health` control reproduced the delay without a database or model call. At 256 offered concurrency, reducing the pool width lowered `/health` p95 from **5.41 s to 1.03 s** and reduced time in the client's pool-scan method from **4.99 s to 0.51 s**. [HTTPX trace extension](https://www.python-httpx.org/advanced/extensions/#trace)

Once requests arrived more quickly, a second bottleneck became visible. The gateway held the shared budget row lock while it waited for separate SQL operations to reserve or settle an attempt. At 256 offered concurrency with smaller client pools, reserve and settle reached **723 ms and 670 ms p95** in the first profiled run. Provider time was **39 ms p95** in that run.

An additional run raised the test-only admission limit to 192 per gateway to compare 512 successful responses on both versions. With faster database operations, more requests reached the provider client together. The gateway's single outbound HTTPX pool showed the same connection-scanning cost. In the outbound A/B trial, the provider fixture's header round trip was 55–67 ms p95 while the adapter call took 620–730 ms p95 with the large shared pool. This higher-limit test uses a five-second provider allowance to compare completed work across both implementations.

## Fixes

- The [stress runner](../scripts/stress_gateway.py) keeps the offered concurrency and assigns up to eight concurrent lanes to each HTTP pool by default. It reports latency before the first header write, full round trips, successful round trips, and response counts. A smaller pool reduces the work per scan while preserving the offered workload. It uses the same HTTP dependencies as the gateway.
- The [PostgreSQL ledger](../app/storage/ledger.py) reserves and inserts each attempt in one SQL statement. Completion and reconciliation each settle the attempt and balances in one statement. The shared budget row remains the authority for admissions across processes. Workspace denials roll back the provisional shared reservation, and only an unsettled attempt can change balances. `RETURNING` connects the writes in the order they depend on each other. [PostgreSQL 17 documentation on data-modifying CTEs](https://www.postgresql.org/docs/17/queries-with.html#QUERIES-WITH-MODIFYING)
- The [provider client](../app/adapters/client.py) uses pools of up to 16 concurrent streams. Their total capacity is the configured worker limit, with up to 32 idle connections across the pools. Recently released slots are reused first so light traffic reuses warm sockets. A stream returns its slot on completion, error, or cancellation.

## Before and after

These are client p95 round trips from the reproduced 4,608-request progression. The baseline uses the earlier ledger and single client and provider pools. The follow-up uses all three fixes.

| Offered concurrency | Requests | Baseline p95 | Follow-up p95 | Follow-up outcomes |
| ---: | ---: | ---: | ---: | --- |
| 16 | 2,048 | 153 ms | 122 ms | 2,048 completed |
| 40 | 2,048 | 1.14 s | 312 ms | 2,048 completed |
| 256 | 512 | 5.23 s | 1.81 s | 392 completed, 120 `429 router_busy` |

The baseline completed all 512 requests in its last stage with the client supplying them more slowly. The follow-up reached the configured gateway admission limits and shed excess work. Successful p95 was **1.82 s** and throughput for successful requests rose from **88 to 142 per second** in that stage. Test spend across all three stages matched the sum of completed fixture calls, **22,816 micros**. The ledger ended with zero outstanding reservations or breaches.

To isolate the SQL change, a separate before/after/after/before test used eight-lane pools on both implementations. At concurrency 40, all 512 requests completed in each run. Successful p95 fell from **419–444 ms to 255–277 ms**. Reserve p95 fell from **176–198 ms to 15–17 ms** and settlement p95 fell from **189–194 ms to 16–17 ms**. At 256 offered concurrency under the original limits, successful p95 was **1.86–1.90 s before and 1.93–2.01 s after**. The gateway completed **298–300 before and 338–349 after**, equivalent to approximately **111–114 and 135–141 successful requests per second** in those bursts. More requests were admitted while the shared ledger and overload limits remained in force.

To isolate the shipped outbound change, both sides used the updated ledger and eight-lane load clients. With the usual 64-request limit per gateway, successful p95 fell from **2.07 s to 1.59 s** and provider-call p95 fell from **357 ms to 121 ms**. Completions increased from **340 to 405** and the rest were `429 router_busy`. With the higher 192-request test limit, all 512 completed in each repeat. The end-to-end p95 ranges overlapped at **2.21–3.38 s before and 2.70–3.08 s after**.

OpenCode independently reviewed the ledger, provider pool, and benchmark. The review led to reporting per-replica outcomes and successful p95, stopping new work after a transport failure, tracking duplicate IDs across stages, and testing lane and provider-stream cancellation. The rerun also exercised budget denial, atomic admission, provider fallback, late settlement, and a 768-request workspace isolation test.

The final suite passed 38 tests with PostgreSQL 17. The rebuilt Windows Compose gateway retained its ledger and completed another 64 fixture requests. Those requests booked 320 micros with zero outstanding reservations.

## Reproduce locally

Start two disposable loopback gateways against one PostgreSQL ledger and a local fixture provider. Use a disposable client key and registry with JSON support for the mixed workload. The script always requests local-only routing and sends one bounded request per sample. Run the same command and configuration on each revision when comparing results.

```powershell
$env:ROUTER_API_KEY = '<fixture client key>'
uv run --locked python -m scripts.stress_gateway --gateway http://127.0.0.1:18783 --gateway http://127.0.0.1:18786 --request-cap-micros 10000 --json-every 11 --output artifacts/gateway-stress.json
```

The default stages are `2048:16`, `2048:40`, and `512:256`. Repeat `--stage REQUESTS:CONCURRENCY` to use a different workload. `--pool-size 256` reproduces the original single-pool shape at those stages. Each lane sends its next request after the previous one returns, and pools are reused across stages. Compare runs with the same stage order. Each gateway receives a consistent share of request indices, while instantaneous concurrency can vary by replica. The report includes per-replica status counts, effective options, dependency versions, and separate latency distributions for successes, overload responses, and all outcomes.

The runner stops offering new work if it loses a response ID, including on a client timeout. It records any outstanding client results and skips later stages. A request already submitted to the gateway may still complete and settle. The command also returns a failure status for unexpected outcomes, duplicate response IDs across stages, or a stage without any successful requests.

This measures a local fixture and a shared PostgreSQL ledger. A staging capacity target still depends on the models, workload, topology, and acceptable rejection rate.

For real GGUF inference, [the Windows model capacity report](local-model-capacity.md) shows how to size llama.cpp slots and use the runner's custom prompts, output limits, and token-throughput reporting.
