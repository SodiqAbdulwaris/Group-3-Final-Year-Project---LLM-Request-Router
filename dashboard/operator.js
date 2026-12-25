"use strict";

const el = (id) => document.getElementById(id);
const form = el("connect");
const historyPanel = el("overview");
const refreshed = el("updated");
const refreshButton = el("refresh");
const disconnectButton = el("disconnect");
const statusLine = el("status");
const submitButton = form.querySelector("button");
const keyInput = el("operator-key");
const counts = new Intl.NumberFormat();
const dollars = new Intl.NumberFormat(undefined, {
  style: "currency",
  currency: "USD",
  maximumFractionDigits: 6,
});

let token = "";
let pending = null;

function setStatus(message, isError = false) {
  statusLine.textContent = message;
  statusLine.dataset.error = String(isError);
}

function fmtCount(value) {
  return Number.isFinite(value) ? counts.format(value) : "—";
}

function fmtDollars(micros) {
  return Number.isFinite(micros) ? dollars.format(micros / 1_000_000) : "—";
}

function showCounts(prefix, summary, states) {
  let total = 0;
  for (const state of states) {
    const value = summary[state] ?? 0;
    el(`${prefix}-${state}`).textContent = fmtCount(value);
    total += value;
  }
  el(`${prefix}-total`).textContent = fmtCount(total);
}

function showDeployments(deployments) {
  const rows = el("deployment-rows");
  rows.replaceChildren();
  if (!deployments.length) {
    const row = rows.insertRow();
    const cell = row.insertCell();
    cell.colSpan = 3;
    cell.textContent = "No deployments recorded.";
    return;
  }
  const labels = {closed: "Closed", open: "Open", half_open: "Half-open", "half-open": "Half-open"};
  for (const deployment of deployments) {
    const row = rows.insertRow();
    const name = document.createElement("th");
    name.scope = "row";
    name.textContent = deployment.id;
    row.append(name);
    row.insertCell().textContent = labels[deployment.state] ?? "Unknown";
    const status = document.createElement("span");
    status.className = "state";
    if (typeof deployment.available === "boolean") {
      status.dataset.available = String(deployment.available);
      status.textContent = deployment.available ? "Available" : "Unavailable";
    } else {
      status.textContent = "Unknown";
    }
    row.insertCell().append(status);
  }
}

function render(summary) {
  const windowNote = el("recent-window");
  windowNote.hidden = !Number.isFinite(summary.recent_limit);
  if (!windowNote.hidden) {
    windowNote.textContent = `Activity covers up to ${fmtCount(summary.recent_limit)} recent requests and attempts each.`;
  }
  showCounts("request", summary.requests, ["completed", "refused", "failed"]);
  showCounts("attempt", summary.attempts, ["completed", "failed", "uncertain"]);
  for (const rank of ["p50", "p95"]) {
    const value = summary.latency[`${rank}_ms`];
    el(`latency-${rank}`).textContent = Number.isFinite(value) ? `${fmtCount(value)} ms` : "—";
  }

  const budget = summary.budget;
  const {limit_usd_micros: limit, spent_usd_micros: spent, reserved_usd_micros: reserved} = budget;
  el("budget-limit").textContent = fmtDollars(limit);
  el("budget-spent").textContent = fmtDollars(spent);
  el("budget-reserved").textContent = fmtDollars(reserved);
  el("budget-remaining").textContent = fmtDollars(limit - spent - reserved);
  el("budget-frozen").hidden = budget.frozen !== true;
  el("breaches").hidden = !Number.isFinite(budget.breaches);
  el("budget-breaches").textContent = fmtCount(budget.breaches);
  showDeployments(summary.deployments);
}

function disconnect() {
  pending?.abort();
  token = "";
  historyPanel.hidden = true;
  for (const value of historyPanel.querySelectorAll(".metric-value, dd")) value.textContent = "—";
  el("deployment-rows").replaceChildren();
  el("recent-window").textContent = "";
  refreshButton.hidden = true;
  disconnectButton.hidden = true;
  form.hidden = false;
  keyInput.value = "";
  refreshed.textContent = "Connect to view gateway activity.";
  setStatus("");
}

async function fetchSummary() {
  if (pending || !token) return;

  const controller = new AbortController();
  pending = controller;
  const timer = window.setTimeout(() => controller.abort(), 8000);
  submitButton.disabled = true;
  refreshButton.disabled = true;
  setStatus("Loading gateway activity…");

  try {
    const response = await fetch("/ops/summary", {
      headers: {Authorization: `Bearer ${token}`},
      cache: "no-store",
      credentials: "omit",
      redirect: "error",
      signal: controller.signal,
    });
    if (response.status === 401 || response.status === 403) {
      disconnect();
      setStatus("Access denied. Check the operator key and try again.", true);
      keyInput.focus();
      return;
    }
    if (!response.ok) throw new Error("Gateway unavailable");
    const summary = await response.json();
    if (!token) return;

    const wasConnecting = form.hidden === false;
    render(summary);
    form.hidden = true;
    historyPanel.hidden = false;
    refreshButton.hidden = false;
    disconnectButton.hidden = false;
    refreshed.textContent = `Updated ${new Date().toLocaleTimeString()}`;
    setStatus("");
    if (wasConnecting) disconnectButton.focus();
  } catch {
    if (!token) return;
    if (historyPanel.hidden) token = "";
    const message = historyPanel.hidden
      ? "Could not load gateway activity. Check that the gateway is running and try again."
      : "Could not refresh. The previous snapshot is still displayed.";
    setStatus(message, true);
  } finally {
    window.clearTimeout(timer);
    pending = null;
    submitButton.disabled = false;
    refreshButton.disabled = false;
  }
}

form.addEventListener("submit", (event) => {
  event.preventDefault();
  if (pending) return;
  token = keyInput.value;
  keyInput.value = "";
  void fetchSummary();
});
refreshButton.addEventListener("click", () => void fetchSummary());
disconnectButton.addEventListener("click", () => {
  disconnect();
  keyInput.focus();
});
