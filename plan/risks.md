# Risks

This file tracks what could hurt the build. Each risk points to an assumption or decision where the reasoning lives.

| Risk | Impact | Mitigation | Linked to |
|---|---|---|---|
| Scope creep into dashboard, wizard or onboarding | High | Mark as extension; do not build until Must items are green | D-002 |
| Local cost basis chosen too low so local models always win | High | Explicit basis plus half/normal/double sensitivity check | A-002 |
| Embedding or k-NN breaks the 100 ms target | High | Measure early; exact k-NN first; HNSW only if needed | A-004 |
| Data leakage makes results look better than reality | High | Grouped split; fit only on train/validation | A-003 |
| No aligned scored outputs for chosen models | High | Freeze pool after data check; never fill gaps with unrelated averages | A-003 |
| Uncertain spend released too early | Medium | Keep reservation held until usage known or conservatively charged | D-004 |
| Secrets or raw prompts appear in logs | High | Reference secrets; redacted decision records; log test | D-004 |
| Team consensus stalls | Medium | One-day rule; team lead decides and records reason | D-006 |
| Two members become inactive | Medium | Named backups from Phase 0; reduce absorbed scope | A-001 |
| Supervisor unavailable at gates | Medium | Written summaries; mark pending, do not assume approval | A-005 |
| Exam periods cut capacity | Medium | Use Light mode; fewer units, same gates | capacity doc |
