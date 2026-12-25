"""Streamlit console. This process calls the gateway with session-scoped credentials."""
import hashlib
import json
import os
import re
from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid4

import httpx
import streamlit as st

API_URL = os.environ.get("ROUTER_UI_API_URL", "http://127.0.0.1:8000").rstrip("/")
PUBLIC_API_URL = os.environ.get("ROUTER_PUBLIC_API_URL", API_URL + "/v1")
ASSETS = Path(__file__).resolve().parent / "frontend"
DEPLOYMENT_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,79}")
PROVIDERS = {
    "openai": "OpenAI",
    "deepseek": "DeepSeek",
    "zai": "Z.ai",
    "alibaba": "Alibaba Cloud",
    "gemini": "Google Gemini",
    "anthropic": "Anthropic",
}
ERROR_MESSAGES = {
    "invalid_request": "The gateway rejected these settings. Check the fields and workspace policy.",
    "no_eligible_deployment": "No deployment meets these constraints. Inspect the route to see the exclusions.",
    "global_budget_exhausted": "The routing budget cannot cover the next attempt.",
    "workspace_budget_exhausted": "The workspace budget cannot cover the next attempt.",
    "deployment_unavailable": "Eligible deployments are busy or temporarily unavailable.",
    "upstream_timeout": "The model did not respond within its time allowance.",
    "deadline_exceeded": "The routing deadline expired.",
    "upstream_unavailable": "No eligible model could complete this request.",
    "provider_rejected": "The provider rejected the request. Check the model, key, and provider account.",
    "decision_not_found": "No decision was found for that request ID.",
    "router_busy": "The router is at capacity. Try again shortly.",
    "storage_unavailable": "The router could not reach its storage service.",
    "workspaces_disabled": "Workspace management requires a configured PostgreSQL-backed gateway.",
    "workspace_item_not_found": "This workspace resource could not be found.",
    "workspace_limit_reached": "The workspace or gateway has reached its configured resource limit.",
    "workspace_budget_exceeds_global_limit": "Choose a workspace budget within the shared gateway limit.",
    "unsupported_provider_capability": "This provider does not support the selected capability.",
    "calibration_duplicate_prompt": "Give each calibration case a different prompt.",
    "calibration_mixed_tasks": "Use one task type per calibration run.",
    "calibration_cost_cap": "Increase the approved cap or reduce the cases or output limit. Check the gateway's per-request limit.",
    "calibration_context_limit": "The prompts and output allowance must fit the provider's limits.",
    "calibration_in_progress": "This workspace already has a calibration running.",
    "calibration_connection_changed": "The connection changed during calibration. Run a new calibration for the current connection.",
    "calibration_usage_unavailable": "The provider did not report token usage. Check the operator ledger for the reservation.",
    "calibration_reservation_breach": "Provider usage exceeded the reservation. Check the operator ledger.",
    "workspace_not_found": "The workspace could not be found.",
    "provider_not_found": "This provider connection no longer exists.",
    "key_not_found": "This gateway key no longer exists.",
}
AUTH_PATHS = {
    "client": "/v1/models",
    "operator": "/ops/summary",
    "management": "/manage/workspace",
}
ROLE_STATE = {
    "client": ("chat_history", "chat_result", "route_preview", "playground_prompt", "clear_playground_prompt"),
    "operator": ("operator_summary", "operator_decision", "new_workspace"),
    "management": ("workspace", "issued_key", "connections_notice", "calibration_run", "calibration_cases"),
}
STYLE = """
<style>
[data-testid="stMainBlockContainer"] {max-width: 72rem; padding-top: 2.25rem;}
[data-testid="stSidebar"] {border-right: 1px solid #c5d6db;}
[data-testid="stMetric"] {background: #fff; border: 1px solid #c5d6db; border-radius: .85rem;
  padding: .8rem 1rem;}
[data-testid="stMetricValue"] {font-size: 1.4rem;}
[data-testid="stHeadingWithActionElements"] h1 {letter-spacing: -.045em;}
.console-heading {border-bottom: 1px solid #c5d6db; padding: 0 0 1.05rem; margin-bottom: .4rem;}
.console-heading h1 {font-size: clamp(2.05rem, 5vw, 3rem); letter-spacing: -.05em;
  line-height: 1; margin: 0 0 .65rem;}
.console-heading p {color: #405b66; margin: 0; max-width: 60ch;}
@media (max-width: 600px) {
  [data-testid="stMainBlockContainer"] {padding-top: 1.4rem;}
}
</style>
"""


class GatewayError(Exception):
    """An allowlisted, human-readable gateway failure."""


def gateway(
    method: str, path: str, token: str, *, body: dict | None = None, policy: dict | None = None,
) -> tuple[dict, str | None]:
    if not token or any(not 33 <= ord(character) <= 126 for character in token):
        raise GatewayError("Enter a valid gateway, operator, or workspace key.")
    headers = {"Authorization": f"Bearer {token}", **(policy or {})}
    model_call = path == "/v1/chat/completions" or (method == "PUT" and "/calibrations/" in path)
    timeout = httpx.Timeout(130 if model_call else 12, connect=3)
    try:
        with httpx.Client(timeout=timeout, follow_redirects=False, trust_env=False) as client:
            response = client.request(method, API_URL + path, headers=headers, json=body)
    except httpx.TimeoutException as exc:
        raise GatewayError("The gateway did not respond in time.") from exc
    except (httpx.HTTPError, httpx.InvalidURL) as exc:
        raise GatewayError("The console could not reach the gateway.") from exc

    if response.status_code == 204:
        return {}, response.headers.get("X-Request-ID")
    try:
        content = response.json()
    except ValueError:
        content = None
    if response.is_success:
        if not isinstance(content, dict):
            raise GatewayError("The gateway returned an invalid response.")
        return content, response.headers.get("X-Request-ID")
    if response.status_code in {401, 403}:
        raise GatewayError("This credential does not grant access. Check that you used the right key.")
    if response.status_code == 404 and path in AUTH_PATHS.values():
        raise GatewayError("This gateway does not have the requested access mode enabled.")
    error = content.get("error") if isinstance(content, dict) else None
    code = error.get("code") if isinstance(error, dict) else None
    known_error = ERROR_MESSAGES.get(code) if isinstance(code, str) else None
    raise GatewayError(known_error or f"The gateway returned HTTP {response.status_code}.")


def money(micros: int | None) -> str:
    return "—" if micros is None else f"${Decimal(micros) / 1_000_000:,.6f}"


def show_money(budget: dict) -> None:
    limit, spent, reserved = st.columns(3)
    limit.metric("Budget limit", money(budget.get("limit_usd_micros")))
    spent.metric("Known cost", money(budget.get("spent_usd_micros")))
    reserved.metric("Reserved", money(budget.get("reserved_usd_micros")))
    if budget.get("frozen") or budget.get("breaches", 0):
        st.warning("The spend ledger is frozen or has reconciliation breaches.")


def heading(title: str, summary: str) -> None:
    # Both strings are set by the console, never by a user or provider.
    st.html(f'<header class="console-heading"><h1>{title}</h1><p>{summary}</p></header>')


def disconnect(role: str) -> None:
    for key in (f"{role}_token", *ROLE_STATE[role]):
        st.session_state.pop(key, None)


def authenticate(role: str, label: str) -> str | None:
    token = st.session_state.get(f"{role}_token")
    if token:
        st.button("Disconnect", key=f"{role}_disconnect", on_click=disconnect, args=(role,))
        return token

    with st.form(f"{role}_login", clear_on_submit=True):
        supplied = st.text_input(label, type="password", max_chars=240).strip()
        submitted = st.form_submit_button("Connect", type="primary")
    if submitted and not supplied:
        st.error(f"Enter your {label.lower()}.")
    elif submitted:
        try:
            data, _ = gateway("GET", AUTH_PATHS[role], supplied)
        except GatewayError as exc:
            st.error(str(exc))
        else:
            st.session_state[f"{role}_token"] = supplied
            if role == "management":
                st.session_state.workspace = data
            if role == "operator":
                st.session_state.operator_summary = data
            st.rerun()
    return None


@st.cache_resource(show_spinner=False)
def route_component():
    bundle = ASSETS / "dist" / "route-inspector.js"
    if not bundle.is_file():
        return None
    return st.components.v2.component(
        "group3_route_inspector",
        html='<div class="route-root"></div>',
        css=(ASSETS / "src" / "route-inspector.css").read_text(encoding="utf-8"),
        js=bundle.read_text(encoding="utf-8"),
    )


def show_preview(preview: dict) -> None:
    task = preview.get("task", "unknown")
    tokens = preview.get("estimated_input_tokens", 0)
    output_limit = preview.get("output_token_limit", 0)
    difficulty = preview.get("difficulty", "").title()
    target = preview.get("target_quality")
    policy_info = f" · {difficulty}" if difficulty and target is not None else ""
    if target is not None:
        if any(row.get("evidence") == "benchmark" for row in preview.get("candidates", [])):
            policy_info += f" · Comparable benchmark gap ≤ {preview.get('benchmark_score_margin', 0):.0%}"
        else:
            policy_info += f" · Advisory target {target:.0%}"
    st.caption(f"Task {task}{policy_info} · Estimated input {tokens:,} tokens · Output limit {output_limit:,} tokens")
    fields = (
        "id", "reject", "estimated_cost_usd_micros", "reserve_usd_micros", "latency_ms", "quality", "evidence", "quality_source",
    )
    candidates = [{key: row.get(key) for key in fields} for row in preview.get("candidates", [])]
    component = route_component()
    if component:
        component(data={"selected": preview.get("selected"), "candidates": candidates}, key="candidate_inspector")
    else:
        st.text(f"Selected {preview.get('selected') or 'No eligible deployment'}")
        st.dataframe(candidates, hide_index=True, width="stretch")


def clear_history() -> None:
    for key in ROLE_STATE["client"]:
        st.session_state.pop(key, None)
    st.session_state.clear_playground_prompt = True


def playground() -> None:
    heading("Playground", "Test the gateway and review which deployments meet a request’s policy.")
    token = authenticate("client", "Gateway API key")
    if token is None:
        st.caption("Issue a gateway key from Connections or use the server’s bootstrap client key.")
        return

    with st.expander("Routing controls"):
        mode = st.radio("Routing mode", ("Auto", "Budget"), horizontal=True)
        st.caption("Auto estimates the quality a task needs. Budget ranks eligible models by cost.")
        first, second = st.columns(2)
        local_only = first.checkbox("Local deployments only")
        output = second.number_input("Maximum output tokens", min_value=1, max_value=131072, value=512)
        json_mode = first.checkbox("Require JSON object")
        deadline = second.number_input("Deadline in milliseconds", min_value=100, max_value=120000, value=None,
                                       placeholder="Workspace default")
        cap_usd = first.number_input("Maximum request cost in USD", min_value=0.0, max_value=1e9,
                                      value=None, format="%.6f", placeholder="Workspace default")
        cap = int(Decimal(str(cap_usd)) * 1_000_000) if cap_usd is not None else None
        floor = second.number_input("Minimum suitability", min_value=0.0, max_value=1.0, step=0.05,
                                    value=None, placeholder="Workspace default")
    policy = {"X-Router-Mode": mode.lower()}
    if local_only:
        policy["X-Router-Privacy"] = "local-only"
    for key, value in (("Deadline-Ms", deadline), ("Max-Cost-Micros", cap), ("Quality-Floor", floor)):
        if value is not None:
            policy[f"X-Router-{key}"] = str(value)

    history = st.session_state.get("chat_history", [])
    if history or st.session_state.get("route_preview"):
        st.button("Clear history", on_click=clear_history)
    for message in history:
        with st.chat_message(message["role"]):
            st.text(message["content"])
    if result := st.session_state.get("chat_result"):
        st.caption(result)

    if st.session_state.pop("clear_playground_prompt", False):
        st.session_state.playground_prompt = ""
    prompt = st.text_area("Prompt", key="playground_prompt", height=120, max_chars=24000,
                          placeholder="Ask a question or paste a task to route…")
    with st.container(horizontal=True):
        send = st.button("Send request", type="primary")
        inspect_route = st.button("Inspect route")
    if (send or inspect_route) and not prompt.strip():
        st.error("Enter a prompt.")
    elif send or inspect_route:
        messages = [*history, {"role": "user", "content": prompt.strip()}]
        body = {"model": "auto", "messages": messages, "max_tokens": output}
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        path = "/v1/chat/completions" if send else "/v1/route"
        st.session_state.pop("route_preview", None)
        try:
            with st.spinner("Running request…" if send else "Ranking deployments…"):
                data, request_id = gateway("POST", path, token, body=body, policy=policy)
        except GatewayError as exc:
            st.error(str(exc))
        else:
            if send:
                answer = data["choices"][0]["message"].get("content") or "No text returned."
                st.session_state.chat_history = [*messages, {"role": "assistant", "content": answer}][-20:]
                parts = [data.get("model", "Unknown deployment")]
                if data.get("usage", {}).get("total_tokens") is not None:
                    parts.append(f"{data['usage']['total_tokens']:,} tokens")
                if request_id:
                    parts.append(f"Request {request_id}")
                st.session_state.chat_result = " · ".join(parts)
                st.session_state.clear_playground_prompt = True
                st.rerun()
            st.session_state.route_preview = data
    if preview := st.session_state.get("route_preview"):
        st.subheader("Route preview")
        show_preview(preview)


def show_operator_summary(summary: dict) -> None:
    st.subheader("Gateway activity")
    counts = summary.get("requests", {})
    for column, label, key in zip(st.columns(3), ("Completed", "Refused", "Failed"),
                                  ("completed", "refused", "failed"), strict=True):
        column.metric(label, counts.get(key, 0))
    if limit := summary.get("recent_limit"):
        st.caption(f"Gateway counts and latency use up to {limit:,} recent requests.")
    first, second = st.columns(2)
    latency = summary.get("latency", {})
    for column, label, key in ((first, "Median latency", "p50_ms"), (second, "p95 latency", "p95_ms")):
        value = latency.get(key)
        column.metric(label, "—" if value is None else f"{value:,} ms")
    show_money(summary.get("budget", {}))
    if deployments := summary.get("deployments"):
        st.dataframe(deployments, hide_index=True, width="stretch")


def operator() -> None:
    heading("Operator", "Review gateway activity, inspect recorded decisions, and provision workspaces.")
    token = authenticate("operator", "Operator key")
    if token is None:
        return

    if st.button("Refresh activity"):
        try:
            st.session_state.operator_summary, _ = gateway("GET", "/ops/summary", token)
        except GatewayError as exc:
            st.error(str(exc))
    if summary := st.session_state.get("operator_summary"):
        show_operator_summary(summary)

    with st.expander("Look up a request"):
        with st.form("decision_lookup"):
            requested = st.text_input("Request ID", placeholder="Value from the X-Request-ID header", max_chars=36)
            lookup = st.form_submit_button("Find decision")
        if lookup:
            st.session_state.pop("operator_decision", None)
            try:
                request_id = UUID(requested.strip())
            except ValueError:
                st.error("Enter a valid request UUID.")
            else:
                try:
                    st.session_state.operator_decision, _ = gateway("GET", f"/ops/decisions/{request_id}", token)
                except GatewayError as exc:
                    st.error(str(exc))
        if decision := st.session_state.get("operator_decision"):
            st.json(decision, expanded=False)

    with st.expander("Create a workspace"):
        with st.form("create_workspace", clear_on_submit=True):
            name = st.text_input("Workspace name", max_chars=80)
            budget = st.number_input("Workspace budget in USD", min_value=0.0, max_value=1e9,
                                     value=20.0, format="%.6f")
            create = st.form_submit_button("Create workspace", type="primary")
        if create and not name.strip():
            st.error("Enter a workspace name.")
        elif create:
            try:
                st.session_state.new_workspace, _ = gateway(
                    "POST", "/ops/workspaces", token,
                    body={"name": name.strip(), "budget_usd_micros": int(Decimal(str(budget)) * 1_000_000)},
                )
            except GatewayError as exc:
                st.error(str(exc))
        if workspace := st.session_state.get("new_workspace"):
            st.success("Workspace created.")
            st.text(f"{workspace['name']} · {workspace['id']}")
            st.caption("Copy this management key now. It is shown only here until you dismiss it or disconnect.")
            st.code(workspace["management_key"], language="text", wrap_lines=True)
            st.button("Dismiss management key", on_click=st.session_state.pop, args=("new_workspace", None))


def refresh_workspace(token: str) -> None:
    st.session_state.workspace, _ = gateway("GET", "/manage/workspace", token)


def calibration_panel(token: str, providers: list[dict]) -> None:
    with st.expander("Calibrate a provider"):
        st.caption("Run the same labelled cases on each provider you want to compare. The selected provider receives the prompts and may charge for the calls.")
        scores = [{"Deployment": p["id"], "Task": task, "Correct": profile["correct"], "Samples": profile["samples"],
                   "Score": profile["score"]} for p in providers for task, profile in p.get("calibration", {}).items()]
        if scores:
            st.dataframe(scores, hide_index=True, width="stretch")
        starter = [{"prompt": f"Calculate {left} + {right}. Reply with only the number.", "answer": str(left + right)}
                   for left, right in ((7, 8), (19, 24), (27, 65), (146, 238))]
        with st.form("provider_calibration"):
            chosen = st.selectbox("Deployment to calibrate", [provider["id"] for provider in providers])
            text = st.text_area("Labelled cases (JSON)", value=json.dumps(starter, indent=2), key="calibration_cases",
                                max_chars=65_536, help="Supply 4–32 distinct prompts of one task type and one expected answer per prompt.")
            left, right = st.columns(2)
            cap = left.number_input("Calibration budget (USD micros)", min_value=0, value=100_000)
            output = right.number_input("Calibration output tokens", min_value=1, max_value=128, value=32)
            submitted = st.form_submit_button("Run calibration", type="primary")
        if submitted:
            try:
                cases = json.loads(text)
            except (ValueError, RecursionError):
                st.error("Enter a JSON array of cases with prompt and answer fields.")
            else:
                if not isinstance(cases, list):
                    st.error("Enter a JSON array of cases with prompt and answer fields.")
                else:
                    body = {"cases": cases, "max_output_tokens": output, "max_cost_usd_micros": cap}
                    intent = hashlib.sha256(json.dumps([chosen, body], sort_keys=True).encode()).hexdigest()
                    run = st.session_state.get("calibration_run")
                    # A finished run is replayed by its id, so a repeat submit needs a new one.
                    if run is None or run["intent"] != intent or run.get("result", {}).get("status", "running") != "running":
                        run = {"intent": intent, "path": f"/manage/providers/{chosen}/calibrations/{uuid4()}"}
                    st.session_state.calibration_run = run
                    try:
                        run["result"], _ = gateway("PUT", run["path"], token, body=body)
                        refresh_workspace(token)
                    except GatewayError as exc:
                        st.error(str(exc))
        if run := st.session_state.get("calibration_run"):
            if st.button("Check calibration status"):
                try:
                    run["result"], _ = gateway("GET", run["path"], token)
                    refresh_workspace(token)
                except GatewayError as exc:
                    st.error(str(exc))
            if result := run.get("result"):
                status = result["status"]
                if status == "completed":
                    st.success(f"{result['deployment']} scored {result['correct']}/{result['samples']} on {result['task']}.")
                    st.caption(f"Known cost {money(result['known_cost_usd_micros'])}. Set a quality floor in Playground or your request headers to compare eligible providers.")
                elif status == "failed":
                    st.error(ERROR_MESSAGES.get(result.get("error"), "Calibration failed. Check the gateway and provider logs."))
                else:
                    st.info(f"Calibration status: {status}.")
                if status != "running":
                    st.button("Clear calibration result", on_click=st.session_state.pop, args=("calibration_run", None))


def providers_panel(token: str, workspace: dict) -> None:
    st.subheader("Provider connections")
    providers = workspace.get("providers", [])
    if providers:
        st.dataframe(
            [{"Deployment": p["id"], "Provider": PROVIDERS.get(p["provider"], p["provider"]), "Model": p["model"],
              "Context": p["context_tokens"], "Maximum output": p["max_output_tokens"], "Latency (ms)": p["latency_ms"]}
             for p in providers],
            hide_index=True, width="stretch",
        )
    else:
        st.info("No provider connections have been configured.")

    with st.expander("Add or replace a provider"):
        with st.form("provider_form", clear_on_submit=True):
            first, second = st.columns(2)
            provider = first.selectbox("Provider", tuple(PROVIDERS), format_func=PROVIDERS.__getitem__)
            deployment_id = second.text_input("Deployment ID", max_chars=80, placeholder="team-openai")
            model = first.text_input("Provider model ID", max_chars=200, placeholder="Exact model ID from the provider")
            api_key = second.text_input("Provider API key", type="password", max_chars=4096)
            context = first.number_input("Context tokens", min_value=128, max_value=2_000_000, value=8192)
            output = second.number_input("Maximum output tokens", min_value=1, max_value=131072, value=512)
            input_rate = first.number_input("USD per million input tokens", min_value=0.0, max_value=100_000.0,
                                            value=None, format="%.6f", placeholder="Enter the provider rate")
            output_rate = second.number_input("USD per million output tokens", min_value=0.0, max_value=100_000.0,
                                              value=None, format="%.6f", placeholder="Enter the provider rate")
            latency = first.number_input("Estimated latency in milliseconds", min_value=1, max_value=120_000,
                                         value=3000)
            quality = second.number_input("Suitability prior", min_value=0.0, max_value=1.0, value=None,
                                          placeholder="Optional")
            task_quality = {}
            with st.expander("Task-specific suitability priors"):
                left, right = st.columns(2)
                for index, task in enumerate(("code", "math", "reasoning", "summarization", "extraction", "writing")):
                    column = left if index % 2 == 0 else right
                    score = column.number_input(task.title(), min_value=0.0, max_value=1.0, step=0.05,
                                                value=None, placeholder="Use general prior", key=f"provider_{task}_prior")
                    if score is not None:
                        task_quality[task] = score
            json_mode = st.checkbox("Provider model supports JSON object mode")
            replace = st.checkbox("Replace this connection if the deployment ID already exists")
            save = st.form_submit_button("Save provider", type="primary")
        if save:
            deployment_id = deployment_id.strip()
            if not DEPLOYMENT_ID.fullmatch(deployment_id):
                st.error("Use a deployment ID made of letters, numbers, dots, colons, hyphens, or underscores.")
            elif not model.strip() or not api_key.strip() or input_rate is None or output_rate is None:
                st.error("Enter the model ID, provider key, and both provider prices.")
            elif output >= context:
                st.error("Set the output limit below the context window.")
            elif provider == "anthropic" and json_mode:
                st.error("Leave JSON object mode off for Anthropic deployments.")
            elif not replace and any(p["id"] == deployment_id for p in providers):
                st.error("Choose another deployment ID or confirm replacement.")
            else:
                body = {
                    "provider": provider, "model": model.strip(), "api_key": api_key.strip(),
                    "context_tokens": context, "max_output_tokens": output, "latency_ms": latency,
                    "input_micros_per_token": f"{input_rate:.6f}", "output_micros_per_token": f"{output_rate:.6f}",
                    "json_mode": json_mode, "task_quality": task_quality,
                }
                if quality is not None:
                    body["quality"] = quality
                try:
                    gateway("PUT", f"/manage/providers/{deployment_id}", token, body=body)
                    refresh_workspace(token)
                except GatewayError as exc:
                    st.error(str(exc))
                else:
                    st.session_state.connections_notice = "Provider saved."
                    st.rerun()

    if providers:
        calibration_panel(token, providers)
        with st.expander("Remove a provider"):
            with st.form("remove_provider"):
                chosen = st.selectbox("Deployment to remove", [provider["id"] for provider in providers])
                confirmed = st.checkbox("Confirm provider removal")
                remove_provider = st.form_submit_button("Remove provider")
            if remove_provider and not confirmed:
                st.error("Confirm the removal to continue.")
            elif remove_provider:
                mutate_workspace("DELETE", f"/manage/providers/{chosen}", token, "Provider removed.")


def mutate_workspace(method: str, path: str, token: str, notice: str, body: dict | None = None) -> None:
    try:
        gateway(method, path, token, body=body)
        refresh_workspace(token)
    except GatewayError as exc:
        st.error(str(exc))
    else:
        st.session_state.connections_notice = notice
        st.rerun()


def keys_panel(token: str, workspace: dict) -> None:
    st.subheader("Gateway API keys")
    st.caption("Use this API base URL with model auto in your backend.")
    st.code(PUBLIC_API_URL, language="text", wrap_lines=True)
    keys = workspace.get("keys", [])
    if keys:
        st.dataframe(
            [{"Label": key["label"], "Prefix": key["prefix"], "Created": key["created_at"]} for key in keys],
            hide_index=True, width="stretch",
        )
    else:
        st.info("No gateway API keys have been issued.")

    with st.form("issue_key", clear_on_submit=True):
        label = st.text_input("New key label", max_chars=80, placeholder="Backend production")
        issue = st.form_submit_button("Issue gateway key", type="primary")
    if issue and not label.strip():
        st.error("Enter a label for the gateway key.")
    elif issue:
        try:
            issued, _ = gateway("POST", "/manage/keys", token, body={"label": label.strip()})
        except GatewayError as exc:
            st.error(str(exc))
        else:
            st.session_state.issued_key = issued
            try:
                refresh_workspace(token)
            except GatewayError as exc:
                st.warning(f"The key was issued. Refresh the workspace list when the gateway reconnects. {exc}")
            else:
                st.rerun()

    if issued := st.session_state.get("issued_key"):
        st.success("Gateway key issued.")
        st.caption("Copy the key into your backend’s secret manager. It is shown here until dismissed or disconnected.")
        st.code(issued["key"], language="text", wrap_lines=True)
        st.button("Dismiss gateway key", on_click=st.session_state.pop, args=("issued_key", None))

    if keys:
        with st.expander("Revoke a gateway key"):
            with st.form("revoke_key"):
                labels = {item["id"]: f"{item['label']} ({item['prefix']})" for item in keys}
                chosen = st.selectbox("Key to revoke", tuple(labels), format_func=labels.__getitem__)
                confirmed = st.checkbox("Confirm key revocation")
                revoke = st.form_submit_button("Revoke key")
            if revoke and not confirmed:
                st.error("Confirm the revocation to continue.")
            elif revoke:
                mutate_workspace("DELETE", f"/manage/keys/{chosen}", token, "Gateway key revoked.")


def connections() -> None:
    heading("Connections", "Register provider credentials and issue the keys your backend uses to call the router.")
    token = authenticate("management", "Workspace management key")
    if token is None:
        st.caption("A gateway operator can create a workspace and provide its management key.")
        return

    if notice := st.session_state.pop("connections_notice", None):
        st.success(notice)
    if st.button("Refresh workspace"):
        try:
            refresh_workspace(token)
        except GatewayError as exc:
            st.error(str(exc))
    workspace = st.session_state.workspace
    st.text(f"{workspace['name']} · {workspace['id']}")
    show_money(workspace.get("budget", {}))
    provider_tab, key_tab = st.tabs(("Providers", "Gateway keys"), key="connection_tab", on_change="rerun")
    with provider_tab:
        providers_panel(token, workspace)
    with key_tab:
        keys_panel(token, workspace)


def main() -> None:
    st.set_page_config(page_title="Group 3 Router", layout="wide")
    st.html(STYLE)
    with st.sidebar:
        st.header("Group 3 Router")
        page = st.radio("Console section", ("Playground", "Connections", "Operator"))
    {"Playground": playground, "Connections": connections, "Operator": operator}[page]()


if __name__ == "__main__":
    main()
