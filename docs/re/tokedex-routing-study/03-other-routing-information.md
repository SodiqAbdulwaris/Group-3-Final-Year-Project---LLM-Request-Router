# 3. Should we use routing information outside Artificial Analysis?

Short answer: **yes, but only if it is checked carefully**. It is not unnecessary. It is also not automatically better.

Tokedex’s main routing strength is broad, reviewed model facts from Artificial Analysis plus runtime health and rules. That is good for general comparisons. Our project asks a different question: “For this particular prompt, under this policy, which model should answer?” To answer that, we need information that Artificial Analysis scores cannot give us.

## Why AA data alone is limited

AA facts are useful, but they are general:

- Intelligence Index describes overall benchmark performance.
- Cost per task and time per task are benchmark averages.
- They do not know this user’s prompt, data sensitivity, deadline, or local hardware.
- They do not know which model has answered similar prompts well in our own history.

A router using only AA facts can say “Model A is generally smarter/cheaper/faster”. It cannot say “Model B is good enough for this specific extraction task and is allowed to see this data”. `[Tokedex router docs]`, `[Group 3 walkthrough section 1]`

## Useful extra information

### 1. Prompt-level signals

Examples:

- Task type: code, summarisation, extraction, maths, general chat.
- Difficulty estimate.
- Input length and expected output length.
- Whether strict JSON or tool calling is needed.
- Whether the text appears sensitive.

This is the main prompt-aware part of our project. `[Group 3 walkthrough FR-05]`

Risk: a bad classifier can make routing worse. We should measure its accuracy and run an ablation without it.

### 2. Similar past requests

If we have scored past prompts, we can find similar examples and see which models did well on them. `[Group 3 walkthrough FR-06]`

This can beat a general benchmark for narrow tasks, but only if:

- past records are allowed to be used;
- scores are trustworthy;
- the new prompt is actually similar;
- missing evidence is shown as missing, not guessed.

### 3. Our own measured latency and cost

Tokedex uses AA cost/time facts and provider/list-price data. We can also measure real latency from our own attempts. `[Tokedex router docs]`, `[Group 3 walkthrough section 2]`

This matters because local models on two RTX 4070 laptops will not behave like a hosted benchmark. Their speed depends on local load, model size, quantisation, and current machine state.

### 4. Health and availability

Both systems need this: timeouts, rate limits, provider outages, local server down, breaker open. `[Tokedex router/*]`, `[Group 3 walkthrough FR-12]`

This is not about choosing the “smartest” model. It is about not calling one that is currently broken.

### 5. Privacy and data location

This should be a hard filter in our project. If a policy says data must stay on-premises or in-country, no score should override it. `[Group 3 walkthrough FR-04, 3.7]`

Tokedex can be self-hosted and can call local models, but our router should treat location as a first-class routing field.

### 6. User policy: quality floor, cost cap, deadline

Tokedex has strategy filters and budgets; our proposal has explicit per-request policies. `[Tokedex router docs]`, `[Group 3 walkthrough PolicyVersion]`

A model can be excellent but still be rejected if it misses the client’s deadline or budget.

## Information we should be careful with

| Extra signal | Use it? | Caution |
|---|---|---|
| Prompt classification | Yes, as an input | Must be cheap and measured |
| Prompt difficulty | Yes, if we can evaluate it | Do not trust it without calibration |
| Similar past prompts | Yes, from permitted records only | Missing scores must stay missing |
| Provider status pages | Maybe later | Useful, but outside our core experiment |
| Live GPU/queue telemetry | Later, not core | Proposal does not require it |
| User feedback / thumbs up/down | Later | Noisy, privacy-sensitive |
| Token prices scraped at runtime | No, not in core | Keep price versions explicit |
| “Vibes” or manual preference | No | Not reproducible |

## A simple rule for deciding

Use an extra signal only if we can answer all five questions:

1. Is it available **before** we call a model?
2. Can we compute it fast enough to keep gateway overhead under the target?
3. Can we store where it came from?
4. Can we test whether it helps?
5. Can we explain it to the supervisor in one sentence?

If the answer is “no” to any of these, leave it out of the main router. It can stay as future work.

## Recommended design for our project

Use three layers:

```text
Hard rules first
capability + context + privacy + health + budget

Prompt-aware estimate second
task type + difficulty + similar scored requests

Selection last
cheapest model that passes the quality floor and deadline
```

This keeps safety simple. A clever predictor never gets to break a hard rule.

## How to prove it helps

Do not claim “extra data makes routing better” without evidence. Run these comparisons:

1. **Fixed model baseline**: always use one model.
2. **Cheapest eligible baseline**: ignore prompt difficulty/past examples.
3. **Rule-based router**: use only hard rules and static facts.
4. **Our hybrid router**: hard rules + prompt signals + past examples.
5. **Ablations**: remove one signal at a time.

Measure quality, cost, latency, gateway overhead, constraint violations, and completion under failures. The protocol should be fixed before we look at held-out results. `[Group 3 walkthrough section 11]`

## Bottom line for teammates

AA data is a good starting point, not a complete answer. Our project becomes interesting when it combines general model facts with prompt-specific evidence and hard privacy/capability rules. But every extra signal adds cost and complexity, so we must prove it helps rather than assume it.
