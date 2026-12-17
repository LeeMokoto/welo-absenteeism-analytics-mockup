"use client";

import { useState } from "react";
import Link from "next/link";
import { Money } from "@/components/platform/Currency";
import { LOSS_META, dayLabel, dayMonth, hours, lossLabel, lossesFor, pct, points, temp, tempDelta } from "../format";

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
// How each period reads in a sentence. A season is read from its start.
const SPAN = { week: "7 days", four_weeks: "4 weeks", quarter: "13 weeks" };
const spanOf = (period, w) => (w.label === "Season" ? null : SPAN[period]);

const LOSS_NOTES = {
  absence: (w, feed) =>
    w.absence_split?.sick != null
      ? `Sick leave ${pct(w.absence_split.sick, 0)} · ${feed.notes?.absence_other || "unplanned other"} ${pct(w.absence_split.other, 0)}`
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

const DRIVER_TAG = {
  absence: "Absence", fatigue: "Fatigue", heat: "Heat", presenteeism: "Presenteeism", acclimatization: "Acclimatization",
};

export default function CapacityOverview({ feed, tenant }) {
  const [period, setPeriod] = useState("four_weeks");
  const w = feed.windows[period];
  const losses = lossesFor(feed);
  const maxLoss = Math.max(...losses.map((k) => w.losses[k]?.hours || 0), 1);
  const units = [...new Set(w.sites.map((s) => s.output_unit))];
  const worst = w.sites[0];
  const quiet = tenant.quietNotes;
  const span = spanOf(period, w);
  const site = tenant.siteSingular;
  const Site = site[0].toUpperCase() + site.slice(1);
  const output = (feed.cost_basis || "").includes("output");
  // "a month" or "this week": how far ahead the open actions are priced.
  const horizon = feed.action_horizon || "a month";
  const horizonTitle = horizon === "a month" ? "this month" : horizon;

  return (
    <>
      <div className="cap-head">
        <div>
          <h1 className="cap-title">Productive capacity</h1>
          <p className="cap-sub">
            {tenant.name} · {feed.sites} {tenant.siteLabel.toLowerCase()} · {feed.crews} {tenant.groupLabel.toLowerCase()} ·{" "}
            {span ? `last ${span}` : `${w.label.toLowerCase()} from ${dayMonth(w.start)}`} to {dayMonth(w.end)}
          </p>
        </div>
        <div className="cap-toggle" role="group" aria-label="Period">
          {PERIODS.map(([key, label]) => (
            <button key={key} type="button" aria-pressed={period === key} onClick={() => setPeriod(key)}>
              {feed.windows[key]?.label || label}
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
            {w.trend_points == null ? "no earlier period to compare" : `${points(w.trend_points)} vs the previous ${span}`}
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
          <div className="cap-tile-label">{output ? "Output lost to health" : "Cost of lost capacity"}</div>
          <div className="cap-tile-value"><Money zar={w.cost_rand} compact /></div>
          <div className="cap-tile-foot">
            at <Money zar={feed.cost_per_hour_rand} /> {feed.cost_basis || "per loaded hour"}
          </div>
        </div>
        <div className="cap-tile is-dark">
          <div className="cap-tile-label">Recoverable with open actions</div>
          <div className="cap-tile-value">{hours(feed.recoverable_hours_month)}</div>
          <div className="cap-tile-foot">{horizon}, from {feed.opportunities.length} proposed actions</div>
        </div>
      </section>

      <section aria-labelledby="cap-where" className="cap-panel">
        <div className="cap-panel-head">
          <h2 id="cap-where">Where the planned hours went</h2>
          <span>Share of {hours(w.planned_hours).replace(" h", "")} planned hours (rostered plus overtime)</span>
        </div>
        <div
          className="cap-stack"
          role="img"
          aria-label={
            `Effective ${pct(w.capacity_ratio)}; ` +
            losses.map((k) => `${lossLabel(k, tenant).toLowerCase()} ${pct(w.losses[k].share)}`).join("; ")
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
                  {lossLabel(k, tenant)}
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

      {feed.drivers?.heat ? <HeatOutlook heat={feed.drivers.heat} units={tenant.units} /> : null}
      {feed.drivers?.fatigue?.variant === "duty-hours" ? <DutyPatterns duty={feed.drivers.fatigue} /> : null}
      {tenant.collar === "white" && feed.drivers?.pulse?.mix?.length ? (
        <PresenteeismMix pulse={feed.drivers.pulse} group={tenant.groupLabel.toLowerCase()} />
      ) : null}

      <section aria-labelledby="cap-sites" className="cap-panel is-flush">
        <div className="cap-panel-head is-padded">
          <h2 id="cap-sites">By {site}</h2>
          <Link href={`/capacity/groups?site=${worst.key}`} className="cap-link">
            Open {tenant.groupLabel.toLowerCase()} view →
          </Link>
        </div>
        <div className="cap-scroll">
          <table className="cap-table">
            <thead>
              <tr>
                <th scope="col">{Site}</th>
                <th scope="col" className="num">{tenant.groupLabel}</th>
                <th scope="col" className="num">Capacity</th>
                {losses.filter((k) => k !== "disruption").map((k) => (
                  <th key={k} scope="col" className="num">{lossLabel(k, tenant)}</th>
                ))}
                <th scope="col" className="num">{feed.output_label || "Output vs plan"}</th>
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
          {feed.output_label || "Output vs plan"} is measured in {units.join(", ").replace(/, ([^,]*)$/, " and $1")}
          {units.length > 1 ? `, depending on the ${site}` : ""}.
          Trend is points of capacity against the previous period. Red marks a {site} below the{" "}
          {pct(feed.target_ratio, 0)} target.
        </p>
      </section>

      <section aria-labelledby="cap-act">
        <h2 id="cap-act" className="cap-h2">Where capacity can be recovered {horizonTitle}</h2>
        <div className="cap-cards">
          {feed.opportunities.map((o) => (
            <div key={o.driver} className="cap-card">
              <span className={`cap-chip is-${o.driver}`}>
                {o.driver === "fatigue" ? lossLabel("fatigue", tenant) : DRIVER_TAG[o.driver] || o.driver}
              </span>
              <div className="cap-card-title">{o.title}</div>
              <div className="cap-card-action">{o.action}</div>
              <div className="cap-card-foot">
                <strong>+{hours(o.recoverable_hours_month)} {horizon}</strong>
                <Link href={`/actions?action=${o.key}`} className="cap-link">Review →</Link>
              </div>
            </div>
          ))}
        </div>
        <p className="cap-foot">
          Each figure is the capacity the change recovers on the hours already planned, worked out by running
          the same model with and without it. Each one waits in the control centre for a person to approve it.
        </p>
      </section>

      {feed.synthetic && !quiet && feed.method ? (
        <MethodNote method={feed.method} units={tenant.units} strain={tenant.driverVariant === "strain"} />
      ) : null}
    </>
  );
}

function MethodNote({ method, units, strain = false }) {
  const asPct = (v) => (v * 100).toFixed(3) + "%";
  if (method.driver === "heat") {
    // Per degree in the tenant's units: a slope per degree C is 1.8 times one per degree F.
    const per = (v) => (v / tempDelta(1, units) * 100).toFixed(2) + "%";
    const deg = units === "imperial" ? "\u00b0F" : "\u00b0C";
    return (
      <p className="cap-method">
        How heat is costed: its effect is estimated from output, within each crew, at {per(method.estimated_per_point)} of
        working time per {deg} of WBGT above {temp(method.reference_score, units)}, averaged across the shift (90% interval{" "}
        {per(method.ci90[0])} to {per(method.ci90[1])}). This data is synthetic, so the true value is known:{" "}
        {per(method.true_per_point)}.{method.applied ? "" : " The interval includes no effect, so none is applied."}
      </p>
    );
  }
  return (
    <p className="cap-method">
      How {strain ? "strain" : "fatigue"} is costed: its effect is estimated from output, within each{" "}
      {strain ? "team" : "crew"}, at {asPct(method.estimated_per_point)} of working time per point of{" "}
      {strain ? "strain score (overtime, backlog weeks and night runs)" : "fatigue score"} above{" "}
      {method.reference_score} (90% interval {asPct(method.ci90[0])} to {asPct(method.ci90[1])}).
      {" "}This data is synthetic, so the true value is known: {asPct(method.true_per_point)}.
      {method.applied ? "" : " The interval includes no effect, so none is applied."}
    </p>
  );
}

// The pulse's causes in the words a manager would use.
const CAUSE_LABELS = {
  Stress: "Stress and mental strain",
  Sleep: "Poor sleep",
  "Back, neck": "Back and neck pain",
  "Colds, flu": "Colds and flu worked through",
  Heat: "Heat",
};

/*
  What presenteeism is made of. For office work it is the largest health loss
  after absence, so the overview breaks it down by the cause people name in the
  pulse. Reported groups only; nobody's answers reach their manager.
*/
function PresenteeismMix({ pulse, group }) {
  const max = Math.max(...pulse.mix.map((m) => m.share || 0), 0.001);
  return (
    <section aria-labelledby="cap-mix" className="cap-panel">
      <div className="cap-panel-head">
        <h2 id="cap-mix">What presenteeism is made of</h2>
        <span>Share of planned hours, from the anonymous pulse</span>
      </div>
      <div className="cap-duty">
        {pulse.mix.map((m) => (
          <div key={m.cause} className="cap-duty-row">
            <span>{CAUSE_LABELS[m.cause] || m.cause}</span>
            <span className="cap-meter"><span style={{ width: `${Math.round(((m.share || 0) / max) * 100)}%` }} /></span>
            <strong>{pct(m.share)}</strong>
            <span className="cap-duty-events" />
          </div>
        ))}
      </div>
      <p className="cap-foot">
        From the {pulse.month} pulse, reported for {group} of 5 or more. Nobody&apos;s answers are shown to their manager.{" "}
        <Link href="/drivers/pulse" className="cap-link">Presenteeism pulse →</Link>
      </p>
    </section>
  );
}

function DutyPatterns({ duty }) {
  const max = Math.max(...duty.patterns.map((p) => p.fatigue_loss || 0), 0.001);
  return (
    <section aria-labelledby="cap-duty" className="cap-panel">
      <div className="cap-panel-head">
        <h2 id="cap-duty">Fatigue by duty pattern</h2>
        <span>Capacity lost, and telematics events per 1,000 km</span>
      </div>
      <div className="cap-duty">
        {duty.patterns.map((p) => (
          <div key={p.pattern} className="cap-duty-row">
            <span>{p.pattern}</span>
            <span className="cap-meter"><span style={{ width: `${Math.round(((p.fatigue_loss || 0) / max) * 100)}%` }} /></span>
            <strong>{pct(p.fatigue_loss)}</strong>
            <span className="cap-duty-events">{p.events} events</span>
          </div>
        ))}
      </div>
      <p className="cap-foot">
        Duty hours from rosters and trip logs. Events are harsh braking and lane departures, counted per route group, not per
        driver.{" "}
        <Link href="/drivers/fatigue" className="cap-link">Fatigue and hours of service →</Link>
      </p>
    </section>
  );
}

function HeatOutlook({ heat, units }) {
  const days = heat.focus_days;
  const max = Math.max(...days.map((d) => d.loss || 0), 0.01);
  return (
    <section aria-labelledby="cap-heat" className="cap-panel">
      <div className="cap-panel-head">
        <h2 id="cap-heat">Heat outlook · {heat.focus_ranch}</h2>
        <span>Daily maximum WBGT and expected capacity loss</span>
      </div>
      <div className="cap-outlook">
        {days.map((d) => (
          <div key={d.date} className="cap-outlook-day">
            <span className="cap-outlook-dow">{dayLabel(d.date).slice(0, 3)}</span>
            <strong className={d.max_c >= 30.56 ? "is-low" : ""}>{temp(d.max_c, units)}</strong>
            <span className="cap-meter"><span style={{ width: `${Math.round(((d.loss || 0) / max) * 100)}%` }} /></span>
            <span className="cap-outlook-loss">{d.loss == null ? "no shifts" : pct(d.loss)}</span>
          </div>
        ))}
      </div>
      <p className="cap-foot">
        Loss starts above {temp(heat.threshold_c, units)} WBGT. The curve is fitted on this grower&apos;s output per crew-hour.{" "}
        <Link href="/drivers/heat" className="cap-link">Heat and acclimatization →</Link>
      </p>
    </section>
  );
}
