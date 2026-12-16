"use client";

import { useState } from "react";
import Link from "next/link";
import { Money } from "@/components/platform/Currency";
import { LOSS_META, dayMonth, hours, lossesFor, pct, points } from "../format";

/*
  Productive capacity overview.

  One tenant's feed, three periods (this week, 4 weeks, quarter), each with the
  period before it for the trend. Everything here is at site or tenant level;
  the crews screen is where groups are compared, and no screen names a person.

  A client component only for the period toggle. It receives the one tenant's
  feed as a prop; the generated module holding every tenant's feed stays on
  the server.
*/

const PERIODS = [
  ["week", "This week"],
  ["four_weeks", "4 weeks"],
  ["quarter", "Quarter"],
];
// How each period reads in a sentence.
const SPAN = { week: "7 days", four_weeks: "4 weeks", quarter: "13 weeks" };

const LOSS_NOTES = {
  absence: (w) =>
    w.absence_split?.sick != null
      ? `Sick leave ${pct(w.absence_split.sick, 0)} · unplanned other ${pct(w.absence_split.other, 0)}`
      : null,
  fatigue: (w, feed) => feed.notes?.fatigue,
  heat: (w, feed) => feed.notes?.heat,
  presenteeism: (w, feed) => {
    const p = feed.notes?.presenteeism;
    if (!p) return null;
    return p.response_rate != null
      ? `From the ${p.pulse_month} pulse, ${pct(p.response_rate, 0)} response`
      : `From the ${p.pulse_month} pulse`;
  },
  disruption: (w, feed) => feed.notes?.disruption,
};

const DRIVER_TAG = { absence: "Absence", fatigue: "Fatigue", heat: "Heat", presenteeism: "Presenteeism" };

export default function CapacityOverview({ feed, tenant }) {
  const [period, setPeriod] = useState("four_weeks");
  const w = feed.windows[period];
  const losses = lossesFor(feed);
  const maxLoss = Math.max(...losses.map((k) => w.losses[k]?.hours || 0), 1);
  const units = [...new Set(w.sites.map((s) => s.output_unit))];
  const worst = w.sites[0];
  const quiet = tenant.quietNotes;

  return (
    <>
      <div className="cap-head">
        <div>
          <h1 className="cap-title">Productive capacity</h1>
          <p className="cap-sub">
            {tenant.name} · {feed.sites} sites · {feed.crews} {tenant.groupLabel.toLowerCase()} ·{" "}
            last {SPAN[period]} to {dayMonth(w.end)}
          </p>
        </div>
        <div className="cap-toggle" role="group" aria-label="Period">
          {PERIODS.map(([key, label]) => (
            <button key={key} type="button" aria-pressed={period === key} onClick={() => setPeriod(key)}>
              {label}
            </button>
          ))}
        </div>
      </div>

      {feed.synthetic && !quiet ? (
        <div className="demo-note indicative">
          Modelled on synthetic crew-day data. Cost uses a placeholder loaded hourly rate.
        </div>
      ) : null}

      <section aria-label="Headline" className="cap-tiles">
        <div className="cap-tile">
          <div className="cap-tile-label">Productive capacity</div>
          <div className="cap-tile-value">{pct(w.capacity_ratio)}</div>
          <div className={"cap-tile-foot" + (w.trend_points < 0 ? " is-down" : "")}>
            {points(w.trend_points)} vs the previous {SPAN[period]}
          </div>
        </div>
        <div className="cap-tile">
          <div className="cap-tile-label">Hours lost to health</div>
          <div className="cap-tile-value">{hours(w.health_loss_hours).replace(" h", "")}</div>
          <div className="cap-tile-foot">
            {pct(w.health_loss_hours / w.planned_hours)} of {hours(w.planned_hours).replace(" h", "")} planned hours
          </div>
        </div>
        <div className="cap-tile">
          <div className="cap-tile-label">Cost of lost capacity</div>
          <div className="cap-tile-value"><Money zar={w.cost_rand} compact /></div>
          <div className="cap-tile-foot">
            at <Money zar={feed.cost_per_hour_rand} /> per loaded hour
          </div>
        </div>
        <div className="cap-tile is-dark">
          <div className="cap-tile-label">Recoverable with open actions</div>
          <div className="cap-tile-value">{hours(feed.recoverable_hours_month)}</div>
          <div className="cap-tile-foot">a month, from {feed.opportunities.length} proposed actions</div>
        </div>
      </section>

      <section aria-labelledby="cap-where" className="cap-panel">
        <div className="cap-panel-head">
          <h2 id="cap-where">Where the planned hours went</h2>
          <span>Share of {hours(w.planned_hours).replace(" h", "")} planned crew hours (rostered plus overtime)</span>
        </div>
        <div
          className="cap-stack"
          role="img"
          aria-label={
            `Effective ${pct(w.capacity_ratio)}; ` +
            losses.map((k) => `${LOSS_META[k].label.toLowerCase()} ${pct(w.losses[k].share)}`).join("; ")
          }
        >
          <div className="cap-stack-effective" style={{ width: pct(w.capacity_ratio, 2) }}>
            Effective {pct(w.capacity_ratio)}
          </div>
          {losses.map((k) => (
            <div key={k} style={{ width: pct(w.losses[k].share, 2), background: LOSS_META[k].color }} />
          ))}
        </div>
        <div className="cap-losses" style={{ gridTemplateColumns: `repeat(${losses.length}, minmax(0, 1fr))` }}>
          {losses.map((k) => {
            const meta = LOSS_META[k];
            const note = LOSS_NOTES[k]?.(w, feed);
            return (
              <div key={k} className="cap-loss">
                <div className="cap-loss-name">
                  <span className="cap-swatch" style={{ background: meta.color }} />
                  {meta.label}
                  {meta.operational ? <span className="cap-tag">not health</span> : null}
                </div>
                <div className="cap-loss-value">
                  {hours(w.losses[k].hours)} <span>{pct(w.losses[k].share)}</span>
                </div>
                <div className="cap-meter">
                  <div style={{ width: `${Math.round((w.losses[k].hours / maxLoss) * 100)}%`, background: meta.color }} />
                </div>
                {note ? <div className="cap-loss-note">{note}</div> : null}
              </div>
            );
          })}
        </div>
      </section>

      <section aria-labelledby="cap-sites" className="cap-panel is-flush">
        <div className="cap-panel-head is-padded">
          <h2 id="cap-sites">By site</h2>
          <Link href={`/capacity/groups?site=${worst.key}`} className="cap-link">
            Open {tenant.groupLabel.toLowerCase()} view →
          </Link>
        </div>
        <div className="cap-scroll">
          <table className="cap-table">
            <thead>
              <tr>
                <th scope="col">Site</th>
                <th scope="col" className="num">{tenant.groupLabel}</th>
                <th scope="col" className="num">Capacity</th>
                {losses.filter((k) => k !== "disruption").map((k) => (
                  <th key={k} scope="col" className="num">{LOSS_META[k].label}</th>
                ))}
                <th scope="col" className="num">Output vs plan</th>
                <th scope="col" className="num">Trend</th>
              </tr>
            </thead>
            <tbody>
              {w.sites.map((s) => (
                <tr key={s.key}>
                  <th scope="row">
                    <Link href={`/capacity/groups?site=${s.key}`}>{s.name}</Link>
                  </th>
                  <td className="num">{s.crews}</td>
                  <td className={"num strong" + (s.capacity_ratio < feed.target_ratio ? " is-low" : "")}>
                    {pct(s.capacity_ratio)}
                  </td>
                  {losses.filter((k) => k !== "disruption").map((k) => (
                    <td key={k} className="num">{pct(s[k])}</td>
                  ))}
                  <td className="num">{pct(s.output_vs_plan, 0)}</td>
                  <td className={"num" + (s.trend_points < 0 ? " is-low" : "")}>{points(s.trend_points, "")}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="cap-foot">
          Output vs plan is measured in {units.join(", ").replace(/, ([^,]*)$/, " and $1")}, depending on the site.
          Trend is points of capacity against the previous period. Red marks a site below the{" "}
          {pct(feed.target_ratio, 0)} target.
        </p>
      </section>

      <section aria-labelledby="cap-act">
        <h2 id="cap-act" className="cap-h2">Where capacity can be recovered this month</h2>
        <div className="cap-cards">
          {feed.opportunities.map((o) => (
            <div key={o.driver} className="cap-card">
              <span className={`cap-chip is-${o.driver}`}>{DRIVER_TAG[o.driver] || o.driver}</span>
              <div className="cap-card-title">{o.title}</div>
              <div className="cap-card-action">{o.action}</div>
              <div className="cap-card-foot">
                <strong>+{hours(o.recoverable_hours_month)} a month</strong>
                <Link href={`/actions?action=open-${o.driver}`} className="cap-link">Review →</Link>
              </div>
            </div>
          ))}
        </div>
        <p className="cap-foot">
          Each figure is the capacity the change recovers on the hours already planned, worked out by running
          the same model with and without it. Each one waits in the control centre for a person to approve it.
        </p>
      </section>

      {feed.synthetic && !quiet && feed.method ? <MethodNote method={feed.method} /> : null}
    </>
  );
}

function MethodNote({ method }) {
  const asPct = (v) => (v * 100).toFixed(3) + "%";
  return (
    <p className="cap-method">
      How fatigue is costed: its effect is estimated from output, within each crew, at {asPct(method.estimated_per_point)} of working time per point of fatigue score above{" "}
      {method.reference_score} (90% interval {asPct(method.ci90[0])} to {asPct(method.ci90[1])}).
      {" "}This data is synthetic, so the true value is known: {asPct(method.true_per_point)}.
      {method.applied ? "" : " The interval includes no effect, so none is applied."}
    </p>
  );
}
