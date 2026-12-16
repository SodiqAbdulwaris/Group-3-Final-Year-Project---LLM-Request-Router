# A-002: Hardware and hosted budget are enough

## Status
Open

## Date
2026-12-16

## Assumption
Two RTX 4070 laptops with 8 GB GPU memory, plus a small hosted API budget, are enough to run local models, failure injection and a capped live pilot.

## Why we believe it
The walkthrough names this hardware and a capped hosted-call budget. The design keeps local models small and avoids large hosted runs.

## How to validate
In Phase 1, run one local model and record tokens/second and memory use. In Phase 4, estimate pilot spend from replay token counts before any live call.

## If it is wrong
Drop the largest local model, reduce k-NN/embedding size, and keep hosted calls to replay only. Report the limitation instead of borrowing money silently.
