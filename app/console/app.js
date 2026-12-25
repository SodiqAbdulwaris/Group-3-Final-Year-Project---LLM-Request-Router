// Gateway console. Credentials live only in this page's memory: reloading signs you out.
"use strict";

const PROVIDERS = {
  openai: "OpenAI", deepseek: "DeepSeek", zai: "Z.ai", alibaba: "Alibaba Cloud",
  gemini: "Google Gemini", anthropic: "Anthropic",
};
const TASKS = ["code", "math", "reasoning", "summarization", "extraction", "writing"];
const REASONS = {
  already_attempted: "Already attempted", privacy: "Privacy policy", capability: "Missing capability",
  context: "Context or output limit", unavailable: "Unavailable", deadline: "Estimated deadline",
  budget: "Reservation exceeds cap", quality: "Below quality floor", insufficient_evidence: "Insufficient evidence",
};
const EVIDENCE = {
  learned: "Learned", benchmark: "Benchmark prior", operator_prior: "Operator prior",
  workspace_calibration: "Calibrated", insufficient: "Insufficient",
};
const ERRORS = {
  invalid_request: "The gateway rejected these settings. Check the fields and workspace policy.",
  calibration_cost_cap: "Increase the approved cap or reduce the cases or output limit. Check the gateway's per-request limit.",
  calibration_connection_changed: "The connection changed during calibration. Run it again.",
  calibration_usage_unavailable: "The provider did not report token usage. Check the operator ledger.",
  calibration_reservation_breach: "Provider usage exceeded the reservation. Check the operator ledger.",
};

const dollars = new Intl.NumberFormat("en-US", {
  style: "currency", currency: "USD", minimumFractionDigits: 6, maximumFractionDigits: 6,
});
const money = (micros) => Number.isFinite(micros) ? dollars.format(micros / 1e6) : "—";
const micros = (usd) => Math.round(Number(usd) * 1e6);

// Every dynamic value goes through textContent (via append), never through HTML parsing.
function h(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else if (key === "value" && "defaultValue" in node) node.defaultValue = value; // survives form.reset()
    else if (key in node && key !== "list") node[key] = value;
    else node.setAttribute(key, value);
  }
  node.append(...children.flat().filter((child) => child !== null && child !== undefined && child !== false));
  return node;
}

async function api(method, path, key, body, headers = {}) {
  if (!/^[\x21-\x7e]+$/.test(key)) throw new Error("Enter a valid gateway, operator, or workspace key.");
  let response;
  try {
    response = await fetch(path, {
      method, redirect: "error", cache: "no-store", credentials: "omit",
      headers: { Authorization: `Bearer ${key}`, ...(body && { "Content-Type": "application/json" }), ...headers },
      body: body && JSON.stringify(body),
      signal: AbortSignal.timeout(130_000),
    });
  } catch {
    throw new Error("The console could not reach the gateway in time.");
  }
  if (response.status === 204) return { data: {} };
  const data = await response.json().catch(() => null);
  if (response.ok && data) return { data, requestId: response.headers.get("X-Request-ID") };
  if (response.status === 401 || response.status === 403) {
    throw new Error("This credential does not grant access. Check that you used the right key.");
  }
  const error = data?.error;
  throw new Error(ERRORS[error?.code] ?? error?.message ?? `The gateway returned HTTP ${response.status}.`);
}

const field = (label, props = {}, tag = "input") => h("label", {}, label, h(tag, props));
const check = (label, name) => h("label", { className: "check" }, h("input", { type: "checkbox", name }), label);
const select = (label, name, options) => h("label", {}, label,
  h("select", { name }, options.map(([value, text]) => h("option", { value }, text))));
const values = (form) => Object.fromEntries(new FormData(form));
const metric = (label, value) => h("div", { className: "metric" }, label, h("b", {}, String(value)));

function table(headings, rows) {
  return h("div", { className: "scroll", tabIndex: 0 }, h("table", {},
    h("thead", {}, h("tr", {}, headings.map((text) => h("th", { scope: "col" }, text)))),
    h("tbody", {}, rows.map((row) => h("tr", {}, row.map((cell) => h("td", {}, cell)))))));
}

function budgetCards(budget) {
  return [
    h("div", { className: "metrics" },
      metric("Budget limit", money(budget.limit_usd_micros)),
      metric("Known cost", money(budget.spent_usd_micros)),
      metric("Reserved", money(budget.reserved_usd_micros))),
    (budget.frozen || budget.breaches > 0) && h("p", { className: "error" }, "The spend ledger is frozen or has reconciliation breaches."),
  ].filter(Boolean);
}

// A form that shows its own errors and ignores a second submit while the first is in flight.
function form(children, submit, onsubmit) {
  const error = h("p", { className: "error", role: "alert" });
  const button = h("button", { type: "submit", className: "primary" }, submit);
  const node = h("form", {}, children, h("div", { className: "row" }, button), error);
  node.addEventListener("invalid", (event) => {
    for (let box = event.target.closest("details"); box; box = box.parentElement.closest("details")) box.open = true;
  }, true);
  node.addEventListener("submit", async (event) => {
    event.preventDefault();
    const pressed = event.submitter ?? button;
    error.textContent = "";
    pressed.disabled = true;
    try {
      await onsubmit(node, pressed);
    } catch (failure) {
      error.textContent = failure.message;
    } finally {
      pressed.disabled = false;
    }
  });
  return node;
}

function panel(title, ...children) {
  return h("details", {}, h("summary", {}, title), children);
}

// Each section is a login form until a key is accepted, then its own view.
function section(id, label, probe, hint, view) {
  const root = document.getElementById(id);
  const body = h("div");
  root.append(body);
  const signOut = () => body.replaceChildren(h("p", { className: "muted" }, hint), form(
    [field(label, { type: "password", name: "key", required: true, maxLength: 240, autocomplete: "off" })],
    "Connect",
    async (node) => {
      const key = values(node).key.trim();
      const { data } = await api("GET", probe, key);
      body.replaceChildren(
        h("button", { type: "button", onclick: signOut }, "Disconnect"),
        ...view(key, data));
    }));
  signOut();
}

// ---- Playground

function candidateTable(preview, eligibleOnly, order) {
  const rows = preview.candidates.filter((c) => !eligibleOnly || !c.reject)
    .sort((a, b) => a[order] - b[order] || a.id.localeCompare(b.id));
  const node = table(["Deployment", "Decision", "Estimated cost", "Reservation", "Latency", "Suitability"],
    rows.map((c) => [
      h("strong", {}, c.id),
      h("span", { className: c.reject ? "bad" : "good" },
        c.reject ? REASONS[c.reject] ?? c.reject : c.id === preview.selected ? "Selected" : "Eligible"),
      money(c.estimated_cost_usd_micros), money(c.reserve_usd_micros), `${c.latency_ms} ms`,
      [Number.isFinite(c.quality) ? `${Math.round(c.quality * 100)}%` : "—",
        h("small", { title: c.quality_source ?? "" }, EVIDENCE[c.evidence] ?? c.evidence)],
    ]));
  node.querySelectorAll("tbody tr").forEach((row, i) => { row.dataset.selected = rows[i].id === preview.selected; });
  return node;
}

function routeTable(preview) {
  const percent = (value) => `${Math.round(value * 100)}%`;
  let rule = "";
  if (preview.target_quality != null) {
    rule = preview.candidates.some((c) => c.evidence === "benchmark")
      ? ` · Comparable benchmark gap ≤ ${percent(preview.benchmark_score_margin ?? 0)}`
      : ` · Advisory target ${percent(preview.target_quality)}`;
    if (preview.difficulty) rule = ` · ${preview.difficulty}${rule}`;
  }
  const only = check("Eligible only", "only");
  const order = select("Sort by", "order", [["estimated_cost_usd_micros", "Estimated cost"],
    ["reserve_usd_micros", "Reservation"], ["latency_ms", "Latency"]]);
  const holder = h("div");
  const draw = () => holder.replaceChildren(candidateTable(preview, only.querySelector("input").checked, order.querySelector("select").value));
  only.addEventListener("change", draw);
  order.addEventListener("change", draw);
  draw();
  const eligible = preview.candidates.filter((c) => !c.reject).length;
  return [
    h("h2", {}, `Route preview: ${preview.selected ?? "no eligible deployment"}`),
    h("p", { className: "muted" },
      `${eligible} of ${preview.candidates.length} eligible · Task ${preview.task}${rule} · Estimated input ${preview.estimated_input_tokens} tokens · Output limit ${preview.output_token_limit} tokens`),
    h("div", { className: "row" }, only, order),
    holder,
  ];
}

function playground(key) {
  let history = [];
  let conversation = 0; // bumped by "Clear history"
  const transcript = h("div");
  const result = h("div", { "aria-live": "polite" });
  const controls = panel("Routing controls",
    h("div", { className: "grid" },
      select("Routing mode", "mode", [["auto", "Auto"], ["budget", "Budget"]]),
      field("Maximum output tokens", { type: "number", name: "output", value: "512", min: "1", max: "131072", required: true }),
      field("Maximum request cost in USD", { type: "number", name: "cap", min: "0", step: "0.000001", placeholder: "Workspace default" }),
      field("Deadline in milliseconds", { type: "number", name: "deadline", min: "100", max: "120000", placeholder: "Workspace default" }),
      field("Minimum suitability", { type: "number", name: "floor", min: "0", max: "1", step: "0.01", placeholder: "Workspace default" })),
    check("Local deployments only", "local"), check("Require JSON object", "json"),
    h("small", {}, "Auto estimates the quality a task needs. Budget ranks eligible models by cost."));
  const inspect = h("button", { type: "submit", value: "inspect" }, "Inspect route");

  const request = form(
    [controls, field("Prompt", { name: "prompt", required: true, maxLength: 24000, placeholder: "Ask a question or paste a task to route…" }, "textarea")],
    "Send request",
    async (node, pressed) => {
      const input = values(node);
      if (!input.prompt.trim()) throw new Error("Enter a prompt.");
      const messages = [...history, { role: "user", content: input.prompt.trim() }];
      const body = { model: "auto", messages, max_tokens: Number(input.output) };
      if (input.json) body.response_format = { type: "json_object" };
      const headers = { "X-Router-Mode": input.mode };
      if (input.local) headers["X-Router-Privacy"] = "local-only";
      if (input.deadline) headers["X-Router-Deadline-Ms"] = input.deadline;
      if (input.cap) headers["X-Router-Max-Cost-Micros"] = String(micros(input.cap));
      if (input.floor) headers["X-Router-Quality-Floor"] = input.floor;
      result.replaceChildren();
      const asked = conversation;
      if (pressed === inspect) {
        const { data } = await api("POST", "/v1/route", key, body, headers);
        if (asked !== conversation) return;
        result.replaceChildren(...routeTable(data));
        return;
      }
      const { data, requestId } = await api("POST", "/v1/chat/completions", key, body, headers);
      if (asked !== conversation) return;
      const answer = data.choices[0].message.content || "No text returned.";
      history = [...messages, { role: "assistant", content: answer }].slice(-20);
      transcript.replaceChildren(...history.map((m) => h("div", { className: "card message" },
        h("small", {}, m.role === "user" ? "You" : "Router"), m.content)));
      const tokens = data.usage?.total_tokens;
      result.replaceChildren(h("p", { className: "muted" },
        [data.model, tokens != null && `${tokens} tokens`, requestId && `Request ${requestId}`].filter(Boolean).join(" · ")));
      node.elements.prompt.value = "";
    });
  request.querySelector(".row").append(inspect);
  const clear = h("button", { type: "button", onclick: () => { conversation += 1; history = []; transcript.replaceChildren(); result.replaceChildren(); } }, "Clear history");
  request.querySelector(".row").append(clear);
  return [transcript, request, result];
}

// ---- Connections

const STARTER_CASES = [[7, 8], [19, 24], [27, 65], [146, 238]]
  .map(([a, b]) => ({ prompt: `Calculate ${a} + ${b}. Reply with only the number.`, answer: String(a + b) }));

function connections(key, workspace) {
  const notice = h("p", { className: "notice", role: "status" });
  const once = h("div"); // a freshly issued key, shown until dismissed
  const view = h("div");
  const calibration = calibrationForm(); // kept across renders so a pending run is not lost

  function say(message, failed = false) {
    notice.className = failed ? "error" : "notice";
    notice.textContent = message;
  }
  async function refresh() {
    render((await api("GET", "/manage/workspace", key)).data);
  }
  // The change already happened; a failed reload must not look like a failed change.
  async function changed(message) {
    try {
      await refresh();
      say(message);
    } catch (failure) {
      say(`${message} The list could not be reloaded, so use Refresh workspace. ${failure.message}`, true);
    }
  }

  function providerForm(providers) {
    const number = (label, name, props) => field(label, { type: "number", name, required: true, ...props });
    return panel("Add or replace a provider", form([
      h("div", { className: "grid" },
        select("Provider", "provider", Object.entries(PROVIDERS)),
        field("Deployment ID", { name: "id", required: true, maxLength: 80, pattern: "[A-Za-z0-9][A-Za-z0-9_.:\\-]*", placeholder: "team-openai" }),
        field("Provider model ID", { name: "model", required: true, maxLength: 200, placeholder: "Exact model ID from the provider" }),
        field("Provider API key", { name: "api_key", type: "password", required: true, maxLength: 4096, autocomplete: "off" }),
        number("Context tokens", "context", { value: "8192", min: "128", max: "2000000" }),
        number("Maximum output tokens", "output", { value: "512", min: "1", max: "131072" }),
        number("USD per million input tokens", "input_rate", { min: "0", max: "100000", step: "0.000001" }),
        number("USD per million output tokens", "output_rate", { min: "0", max: "100000", step: "0.000001" }),
        number("Estimated latency in milliseconds", "latency", { value: "3000", min: "1", max: "120000" }),
        field("Suitability prior", { type: "number", name: "quality", min: "0", max: "1", step: "0.01", placeholder: "Optional" })),
      panel("Task-specific suitability priors", h("div", { className: "grid" }, TASKS.map((task) =>
        field(task, { type: "number", name: `task_${task}`, min: "0", max: "1", step: "0.01", placeholder: "Use general prior" })))),
      check("Provider model supports JSON object mode", "json"),
      check("Replace this connection if the deployment ID already exists", "replace"),
    ], "Save provider", async (node) => {
      const input = values(node);
      if (!input.replace && providers.some((p) => p.id === input.id)) throw new Error("Choose another deployment ID or confirm replacement.");
      const body = {
        provider: input.provider, model: input.model.trim(), api_key: input.api_key.trim(),
        context_tokens: Number(input.context), max_output_tokens: Number(input.output), latency_ms: Number(input.latency),
        input_micros_per_token: Number(input.input_rate).toFixed(6), output_micros_per_token: Number(input.output_rate).toFixed(6),
        json_mode: Boolean(input.json),
        task_quality: Object.fromEntries(TASKS.filter((t) => input[`task_${t}`]).map((t) => [t, Number(input[`task_${t}`])])),
      };
      if (input.quality) body.quality = Number(input.quality);
      await api("PUT", `/manage/providers/${encodeURIComponent(input.id)}`, key, body);
      await changed("Provider saved.");
    }));
  }

  function calibrationForm() {
    let run = null; // reusing the id lets an identical resubmit read the same run back
    const chooser = select("Deployment to calibrate", "id", []);
    const scores = h("div");
    const status = h("div", { "aria-live": "polite" });
    const show = async (data) => {
      const done = data.status === "completed";
      if (run) run.finished = data.status !== "running";
      status.replaceChildren(h("p", { className: done ? "good" : data.status === "failed" ? "bad" : "muted" },
        done ? `${data.deployment} scored ${data.correct}/${data.samples} on ${data.task}. Known cost ${money(data.known_cost_usd_micros)}. Set a quality floor in Playground to use it.`
          : data.status === "failed" ? ERRORS[data.error] ?? `Calibration failed: ${data.error}.` : `Calibration status: ${data.status}.`));
      if (done) await changed("Calibration saved.");
    };
    const node = panel("Calibrate a provider",
      h("p", { className: "muted" }, "Run the same labelled cases on each provider you want to compare. The provider receives the prompts and may charge for the calls."),
      scores,
      form([
        chooser,
        field("Labelled cases (JSON)", { name: "cases", required: true, maxLength: 65536, value: JSON.stringify(STARTER_CASES, null, 2) }, "textarea"),
        h("div", { className: "grid" },
          field("Calibration budget (USD micros)", { type: "number", name: "cap", value: "100000", min: "0", required: true }),
          field("Calibration output tokens", { type: "number", name: "output", value: "32", min: "1", max: "128", required: true })),
      ], "Run calibration", async (node) => {
        const input = values(node);
        let cases;
        try { cases = JSON.parse(input.cases); } catch { cases = null; }
        if (!Array.isArray(cases)) throw new Error("Enter a JSON array of cases with prompt and answer fields.");
        const body = { cases, max_output_tokens: Number(input.output), max_cost_usd_micros: Number(input.cap) };
        const intent = JSON.stringify([input.id, body]);
        if (run?.intent !== intent || run.finished) {
          run = { intent, path: `/manage/providers/${encodeURIComponent(input.id)}/calibrations/${crypto.randomUUID()}` };
        }
        const current = run;
        const recheck = h("button", { type: "button", onclick: async () => {
          try { await show((await api("GET", current.path, key)).data); } catch (error) { status.append(h("p", { className: "error" }, error.message)); }
        } }, "Check calibration status");
        status.replaceChildren(h("p", { className: "muted" }, "Calibrating…"));
        try {
          const { data } = await api("PUT", current.path, key, body);
          await show(data);
          if (data.status === "running") status.append(recheck);
        } catch (failure) {
          status.replaceChildren(recheck);
          throw failure;
        }
      }),
      status);
    node.update = (providers) => {
      const list = chooser.querySelector("select");
      const chosen = list.value;
      list.replaceChildren(...providers.map((p) => h("option", { value: p.id }, p.id)));
      if (providers.some((p) => p.id === chosen)) list.value = chosen;
      const rows = providers.flatMap((p) => Object.entries(p.calibration ?? {}).map(
        ([task, s]) => [p.id, task, `${s.correct}/${s.samples}`]));
      scores.replaceChildren(...(rows.length ? [table(["Deployment", "Task", "Correct"], rows)] : []));
    };
    return node;
  }

  const removal = (title, label, options, path, done) => panel(title, form(
    [select(label, "id", options), h("label", { className: "check" }, h("input", { type: "checkbox", required: true }), "Confirm, this takes effect immediately")],
    title, async (node) => {
      await api("DELETE", `${path}/${encodeURIComponent(values(node).id)}`, key);
      await changed(done);
    }));

  function render(data) {
    const { providers, keys } = data;
    calibration.update(providers);
    view.replaceChildren(...[
      h("p", {}, `${data.name} · ${data.id}`),
      ...budgetCards(data.budget),
      h("h2", {}, "Provider connections"),
      providers.length ? table(["Deployment", "Provider", "Model", "Context", "Maximum output", "Latency (ms)", "Calibrated"],
        providers.map((p) => [p.id, PROVIDERS[p.provider] ?? p.provider, p.model, p.context_tokens, p.max_output_tokens, p.latency_ms,
          Object.entries(p.calibration ?? {}).map(([t, s]) => `${t} ${s.correct}/${s.samples}`).join(", ") || "—"]))
        : h("p", { className: "muted" }, "No provider connections have been configured."),
      providerForm(providers),
      providers.length > 0 && calibration,
      providers.length > 0 && removal("Remove provider", "Deployment to remove", providers.map((p) => [p.id, p.id]), "/manage/providers", "Provider removed."),
      h("h2", {}, "Gateway API keys"),
      h("p", { className: "muted" }, "Use this API base URL with model auto in your backend."),
      h("pre", {}, `${location.origin}/v1`),
      h("small", {}, "This is the address you opened the console on. If clients reach the gateway by another hostname, use that instead."),
      keys.length ? table(["Label", "Prefix", "Created"], keys.map((k) => [k.label, k.prefix, k.created_at]))
        : h("p", { className: "muted" }, "No gateway API keys have been issued."),
      form([field("New key label", { name: "label", required: true, maxLength: 80, placeholder: "Backend production" })],
        "Issue gateway key", async (node) => {
          const { data: issued } = await api("POST", "/manage/keys", key, { label: values(node).label.trim() });
          once.replaceChildren(h("div", { className: "card" },
            h("p", { className: "good" }, "Gateway key issued. Copy it into your backend’s secret manager; it is not shown again."),
            h("pre", {}, issued.key),
            h("button", { type: "button", onclick: () => once.replaceChildren() }, "Dismiss gateway key")));
          await changed("Gateway key issued.");
        }),
      once,
      keys.length > 0 && removal("Revoke key", "Key to revoke", keys.map((k) => [k.id, `${k.label} (${k.prefix})`]), "/manage/keys", "Gateway key revoked."),
    ].filter(Boolean));
  }

  render(workspace);
  const reload = h("button", { type: "button", onclick: () => refresh().then(() => say(""), (error) => say(error.message, true)) }, "Refresh workspace");
  return [reload, notice, view];
}

// ---- Operator

function operator(key, summary) {
  const activity = h("div");
  const render = (data) => {
    const ms = (value) => value == null ? "—" : `${value} ms`;
    activity.replaceChildren(...[
      h("h2", {}, "Gateway activity"),
      h("div", { className: "metrics" },
        metric("Completed", data.requests?.completed ?? 0), metric("Refused", data.requests?.refused ?? 0),
        metric("Failed", data.requests?.failed ?? 0), metric("Median latency", ms(data.latency?.p50_ms)),
        metric("p95 latency", ms(data.latency?.p95_ms))),
      data.recent_limit && h("p", { className: "muted" }, `Counts and latency use up to ${data.recent_limit} recent requests.`),
      ...budgetCards(data.budget ?? {}),
      data.deployments?.length > 0 && table(Object.keys(data.deployments[0]),
        data.deployments.map((row) => Object.values(row).map(String))),
    ].filter(Boolean));
  };
  render(summary);
  const decision = h("pre", { hidden: true });
  const created = h("div");
  return [
    h("button", { type: "button", onclick: async () => {
      try { render((await api("GET", "/ops/summary", key)).data); }
      catch (error) { activity.prepend(h("p", { className: "error" }, error.message)); }
    } }, "Refresh activity"),
    activity,
    panel("Look up a request", form(
      [field("Request ID", { name: "id", required: true, maxLength: 36, pattern: "[0-9a-fA-F\\-]{32,36}", placeholder: "Value from the X-Request-ID header" })],
      "Find decision", async (node) => {
        decision.hidden = true;
        const { data } = await api("GET", `/ops/decisions/${encodeURIComponent(values(node).id.trim())}`, key);
        decision.textContent = JSON.stringify(data, null, 2);
        decision.hidden = false;
      }), decision),
    panel("Create a workspace", form([
      field("Workspace name", { name: "name", required: true, maxLength: 80 }),
      field("Workspace budget in USD", { type: "number", name: "budget", value: "20", min: "0", step: "0.000001", required: true }),
    ], "Create workspace", async (node) => {
      const input = values(node);
      const { data } = await api("POST", "/ops/workspaces", key, { name: input.name.trim(), budget_usd_micros: micros(input.budget) });
      created.replaceChildren(h("div", { className: "card" },
        h("p", { className: "good" }, `Workspace created: ${data.name} · ${data.id}`),
        h("p", {}, "Copy this management key now. It is not shown again."),
        h("pre", {}, data.management_key),
        h("button", { type: "button", onclick: () => created.replaceChildren() }, "Dismiss management key")));
      node.reset();
    }), created),
  ];
}

// ---- Navigation

function route() {
  const current = ["playground", "connections", "operator"].find((id) => location.hash === `#${id}`) ?? "playground";
  for (const link of document.querySelectorAll("nav a")) {
    const active = link.hash === `#${current}`;
    if (active) link.setAttribute("aria-current", "page"); else link.removeAttribute("aria-current");
    document.getElementById(link.hash.slice(1)).hidden = !active;
  }
}

section("playground", "Gateway API key", "/v1/models",
  "Issue a gateway key from Connections, or use the server’s bootstrap client key.", playground);
section("connections", "Workspace management key", "/manage/workspace",
  "A gateway operator can create a workspace and give you its management key.", connections);
section("operator", "Operator key", "/ops/summary", "Use the operator key set on the server.", operator);
addEventListener("hashchange", route);
route();
