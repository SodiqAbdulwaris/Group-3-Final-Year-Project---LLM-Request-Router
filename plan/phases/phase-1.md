# Phase 1 — Walking skeleton

## Outcome to prove

One local model serves a real request end to end, and infeasible requests fail clearly without calling a model.

## Work units

`../work-units/phase-1.md` — T1.1 to T1.5.

## Gate checklist

- [ ] All work units accepted
- [ ] One integration request succeeds through API → filter → selector → Ollama adapter
- [ ] An infeasible request calls no model and returns a reason
- [ ] No raw prompt or credential in logs
- [ ] Registry price/policy versions are immutable (D-004)
- [ ] Hardware baseline recorded (A-002): tokens/second and memory for the local model

## Supervisor consult

None required at this gate unless the local model choice changes the evaluated pool.

## Capacity guidance

Normal mode. This is the first real build phase; keep units small.

## Depends on

Phase 0 gate closed.

## Gate result

Status: **Open**.
