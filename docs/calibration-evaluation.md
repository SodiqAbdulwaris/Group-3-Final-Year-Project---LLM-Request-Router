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

## What this shows

- The mechanism works: scores are measured, stored, and drive selection, and a model below the floor is never used.
- It does **not** show that calibrated Auto beats Budget. In neither pool did it.
- 11 samples are too few. Qwen scored 2/11 on reasoning in calibration and 11/11 on held-out reasoning cases. Temperature was checked and does not explain the hosted gap (qwen-flash: 15/33 at default, 16/33 at 0, on the calibration cases; this one-off check was not saved to `artifacts/`).
- A first hosted run exposed a scoring bug: `(B)` was marked wrong against `B`. It is fixed, and the tables above come from a rerun on a new seed.

## Next steps for a stronger result

1. Allow more than 16 cases, or pool several runs per task.
2. Compare the floor with a confidence bound instead of the raw fraction.
3. Decide what Auto should do when nothing meets the floor: refuse (today) or use the best measured model and say so.
4. Repeat over several seeds and report the spread.
