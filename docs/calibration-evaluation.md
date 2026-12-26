# Calibration evaluation

26 December 2026. Question: after calibrating newly connected models, does Auto with a quality floor pick the cheapest model that is good enough, and how does that compare with Budget?

## Method

- Cases: MMLU, BIG-Bench Hard and GSM8K items from the 348-case development pool of the earlier study. 11 per task (general, math, reasoning) for calibration and 11 different ones per task held out. Items used by the earlier local-model calibration run (26 December, floor 0.6) were excluded. The two hosted runs here share some items with each other. Nothing is fitted on either set.
- The floor was fixed before the held-out calls: 0.8 for the hosted pool, 0.5 for the local pool.
- Arms: Auto with the floor, Budget, and each model alone. 64 output tokens. Held-out calls used temperature 0; calibration calls set none, so they ran at the provider default.
- Script: `scripts/eval_calibration.py`. Raw requests and answers are in `artifacts/` (not committed).
- Token prices are **assumed** relative rates, not provider tariffs.

## Hosted pool (Alibaba Model Studio)

| Arm | Correct of 33 | Refused | Cost, USD micros |
| --- | --- | --- | --- |
| Auto, floor 0.8 | 11 | 22 | 2,201 |
| Budget (always qwen-flash) | 23 | 0 | 297 |
| Only qwen-plus | 22 | 0 | 2,110 |
| Only qwen-max | 28 | 0 | 5,978 |

Auto answered reasoning only, with qwen-max, and got 11/11. On general and math no model reached 0.8 in calibration (best 0.73), so it refused. Calibration cost 8,019.

## Local pool (Qwen 2.5 VL 3B and Gemma 4 E4B, RTX 4070 Laptop)

| Arm | Correct of 33 | Cost, USD micros | p95 ms |
| --- | --- | --- | --- |
| Auto, floor 0.5 | 20 | 562 | 128 |
| Budget (always Qwen) | 22 | 430 | 92 |
| Only Gemma | 22 | 922 | 1,107 |

Auto sent reasoning to Gemma because Qwen calibrated at 2/11 there. On the held-out reasoning cases Qwen scored 11/11 and Gemma 9/11. Calibration cost 1,244.

## How many calibration cases are needed

Later the same day, every model in the hosted pool answered all 446 general, math and reasoning cases from both earlier plans once. `scripts/calibration_sample_size.py` then repeated calibration 2,000 times offline on random draws, applied the floor rule, and scored the choice on different cases.

Accuracy of each model on the whole pool:

| Model | General (316) | Math (51) | Reasoning (79) |
| --- | --- | --- | --- |
| qwen-flash | 47% | 53% | 76% |
| qwen-plus | 65% | 63% | 61% |
| qwen-max | 79% | 80% | 96% |

"Cheapest" is qwen-flash on the same requests Auto answered. Price is Auto's token rate relative to qwen-flash, using the assumed rates.

| Floor | Calibration cases | Auto answered | Auto correct | Cheapest correct | Price |
| --- | --- | --- | --- | --- | --- |
| 0.6 | 4 | 91% | 68% | 59% | 5.4x |
| 0.6 | 11 | 98% | 68% | 59% | 5.3x |
| 0.6 | 32 | 100% | 70% | 59% | 5.7x |
| 0.8 | 4 | 60% | 77% | 63% | 10.7x |
| 0.8 | 11 | 76% | 78% | 61% | 11.6x |
| 0.8 | 24 | 62% | 84% | 64% | 15.4x |
| 0.8 | 32 | 69% | 83% | 62% | 15.5x |

- With a measured floor, Auto is more accurate than always using the cheapest model, and pays more for it. This is a trade, not a saving.
- At floor 0.8 more cases mostly make the floor stricter in effect: fewer lucky draws pass, so Auto refuses more and uses qwen-max more. About 24 cases per task is where accuracy levels off. The limit was 16 when this was run and is now 32.
- This is a simulation on one model pool. Tasks are weighted equally, draws reuse the same answers, and math has only 51 cases. It is evidence for choosing a sample size, not a measurement of production traffic.

## What the two live runs show

- The mechanism works: scores are measured, stored, and drive selection, and a model below the floor is never used.
- It does **not** show that calibrated Auto beats Budget. In neither pool did it.
- 11 samples are noisy. Qwen scored 2/11 on reasoning in calibration and 11/11 on held-out reasoning cases. Temperature was checked and does not explain the hosted gap (qwen-flash: 15/33 at default, 16/33 at 0, on the calibration cases; this one-off check was not saved to `artifacts/`).
- A first hosted run exposed a scoring bug: `(B)` was marked wrong against `B`. It is fixed, and the tables above come from a rerun on a new seed.

## Next steps for a stronger result

1. Calibrate with 24 to 32 cases per task and repeat the live comparison. A provider that rate-limits can still fail a long run.
2. Compare the floor with a confidence bound instead of the raw fraction.
3. Decide what Auto should do when nothing meets the floor: refuse (today) or use the best measured model and say so.
4. Repeat over several seeds and report the spread.
