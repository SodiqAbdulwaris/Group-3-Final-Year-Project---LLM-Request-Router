import React, { useId, useState } from "react";
import { createRoot } from "react-dom/client";

const roots = new WeakMap();
const reasons = {
  already_attempted: "Already attempted",
  privacy: "Privacy policy",
  capability: "Missing capability",
  context: "Context or output limit",
  unavailable: "Unavailable",
  deadline: "Estimated deadline",
  budget: "Reservation exceeds cap",
  quality: "Below quality floor",
  insufficient_evidence: "Insufficient evidence",
};
const dollars = new Intl.NumberFormat("en-US", {
  style: "currency", currency: "USD", minimumFractionDigits: 6, maximumFractionDigits: 6,
});
const money = (micros) => Number.isFinite(micros) ? dollars.format(micros / 1e6) : "—";
const percent = (probability) => Number.isFinite(probability) ? `${Math.round(probability * 100)}%` : "—";
const evidence = {
  learned: "Learned", benchmark: "Benchmark prior", operator_prior: "Operator prior", workspace_calibration: "Calibrated", insufficient: "Insufficient",
};

function RouteInspector({ decision }) {
  const id = useId();
  const [eligibleOnly, setEligibleOnly] = useState(false);
  const [order, setOrder] = useState("estimated_cost_usd_micros");
  const candidates = decision.candidates ?? [];
  const shown = candidates
    .filter((candidate) => !eligibleOnly || !candidate.reject)
    .sort((a, b) => (a[order] ?? Infinity) - (b[order] ?? Infinity) || a.id.localeCompare(b.id));

  return (
    <section aria-label="Route candidates" className="inspector">
      <header className="inspector-header">
        <div>
          <h3>{decision.selected ?? "No eligible deployment"}</h3>
          <p>{decision.selected ? "Selected in the preview" : "Review the exclusions below"}
            {" · "}{candidates.filter((item) => !item.reject).length} of {candidates.length} eligible</p>
        </div>
        <div className="controls">
          <label className="check">
            <input type="checkbox" checked={eligibleOnly} onChange={(event) => setEligibleOnly(event.target.checked)} />
            Eligible only
          </label>
          <label htmlFor={id}>Sort by</label>
          <select id={id} value={order} onChange={(event) => setOrder(event.target.value)}>
            <option value="estimated_cost_usd_micros">Estimated cost</option>
            <option value="reserve_usd_micros">Reservation</option>
            <option value="latency_ms">Latency</option>
          </select>
        </div>
      </header>
      {shown.length ? (
        <div className="table-scroll" tabIndex={0} aria-label="Candidate estimates">
          <table>
            <thead><tr>
              <th scope="col">Deployment</th><th scope="col">Decision</th>
              <th scope="col">Estimated cost</th><th scope="col">Reservation</th>
              <th scope="col">Latency</th><th scope="col">Suitability</th>
            </tr></thead>
            <tbody>{shown.map((candidate) => (
              <tr key={candidate.id} data-selected={candidate.id === decision.selected}>
                <th scope="row">{candidate.id}</th>
                <td><span className={candidate.reject ? "excluded" : "eligible"}>
                  {candidate.reject ? reasons[candidate.reject] ?? candidate.reject
                    : candidate.id === decision.selected ? "Selected" : "Eligible"}
                </span></td>
                <td>{money(candidate.estimated_cost_usd_micros)}</td>
                <td>{money(candidate.reserve_usd_micros)}</td>
                <td>{candidate.latency_ms} ms</td>
                <td>{percent(candidate.quality)}<small title={candidate.quality_source ?? undefined}>{evidence[candidate.evidence] ?? candidate.evidence}</small></td>
              </tr>
            ))}</tbody>
          </table>
        </div>
      ) : <p className="empty" role="status">No candidates match this filter.</p>}
    </section>
  );
}

export default function mount({ parentElement, data }) {
  const node = parentElement.querySelector(".route-root");
  if (!roots.has(node)) roots.set(node, createRoot(node));
  roots.get(node).render(<RouteInspector decision={data} />);
}
