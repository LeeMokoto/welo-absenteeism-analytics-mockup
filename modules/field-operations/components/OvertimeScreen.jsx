import { CurrencyNote, Money } from "@/components/platform/Currency";
import { OVERTIME_CATEGORIES } from "../model";
import { num } from "@/modules/sick-leave/format";

/*
  Overtime and cost: HR and finance's screen.

  One overtime bill, split by why it was worked, so the share that absence
  drives is visible next to the shares it does not: faults and storms, theft
  and vandalism repairs, planned maintenance. Only the absence cover share is
  something this product can move, and the screen says so rather than
  claiming the whole bill.

  A server component: amounts render through the Money leaf.
*/

const COLOURS = {
  absence: "var(--red)",
  faults: "var(--ink-soft)",
  theft: "var(--medium)",
  maintenance: "var(--ink-faint)",
};

export default function OvertimeScreen({ history, cover, rate }) {
  const sum = (k) => history.reduce((a, r) => a + r.rand[k], 0);
  const total = history.reduce((a, r) => a + r.totalRand, 0);
  const absence = sum("absence");
  const share = absence / total;
  const forecast = cover.reduce((a, c) => a + c.coverRand, 0);
  const forecastHours = cover.reduce((a, c) => a + c.coverHours, 0);

  return (
    <div>
      <div className="grid grid-4">
        <Tile label="Overtime, last 12 months" value={<Money zar={total} compact />} unit="All regions, modelled" />
        <Tile label="Driven by absence cover" value={<Money zar={absence} compact />} unit={`${Math.round(share * 100)}% of the bill`} />
        <Tile label="Critical role call-in, next 14 days" value={<Money zar={forecast} compact />} unit={`${num(forecastHours)} hours, five critical roles only`} />
        <Tile label="If absence cover fell by a tenth" value={<Money zar={absence * 0.1} compact />} unit="A year, illustrative" />
      </div>

      <div className="card section">
        <div className="card-title">Why overtime was worked, by region</div>
        <p className="card-note">
          The last twelve months, split four ways. Faults, storms, theft and planned work are the
          network&apos;s; absence cover is the part workforce health can reduce.
        </p>
        <div style={{ display: "grid", gap: 14, marginTop: 8 }}>
          {history.map((r) => (
            <div key={r.key} style={{ display: "grid", gridTemplateColumns: "140px 1fr 110px", gap: 14, alignItems: "center" }}>
              <div style={{ fontWeight: 600, fontSize: 14 }}>{r.name}</div>
              <div style={{ display: "flex", height: 18, borderRadius: 5, overflow: "hidden", background: "var(--cream-2)" }}>
                {OVERTIME_CATEGORIES.map((c) => (
                  <div
                    key={c.key}
                    title={`${c.label}: ${Math.round((r.hours[c.key] / r.totalHours) * 100)}%`}
                    style={{ width: `${(r.hours[c.key] / r.totalHours) * 100}%`, background: COLOURS[c.key] }}
                  />
                ))}
              </div>
              <div style={{ textAlign: "right", fontVariantNumeric: "tabular-nums", fontSize: 13.5 }}>
                <Money zar={r.totalRand} compact />
              </div>
            </div>
          ))}
        </div>
        <div className="caption" style={{ display: "flex", flexWrap: "wrap", gap: 18, marginTop: 16 }}>
          {OVERTIME_CATEGORIES.map((c) => (
            <span key={c.key}>
              <span style={{ display: "inline-block", width: 12, height: 12, borderRadius: 3, background: COLOURS[c.key], marginRight: 6, verticalAlign: "-1px" }} />
              {c.label}
            </span>
          ))}
        </div>
      </div>

      <div className="card section">
        <div className="card-title">Overtime by region and cause</div>
        <div style={{ overflowX: "auto" }}>
          <table className="data">
            <thead>
              <tr>
                <th style={{ cursor: "default" }}>Region</th>
                <th style={{ cursor: "default" }}>Field staff</th>
                {OVERTIME_CATEGORIES.map((c) => (
                  <th key={c.key} style={{ cursor: "default" }}>{c.label}</th>
                ))}
                <th style={{ cursor: "default" }}>Total</th>
                <th style={{ cursor: "default" }}>Absence share</th>
                <th style={{ cursor: "default" }}>Critical role call-in, 14 days</th>
              </tr>
            </thead>
            <tbody>
              {history.map((r) => {
                const c = cover.find((x) => x.key === r.key);
                return (
                  <tr key={r.key}>
                    <td>{r.name}</td>
                    <td>{num(r.workforce)}</td>
                    {OVERTIME_CATEGORIES.map((cat) => (
                      <td key={cat.key}><Money zar={r.rand[cat.key]} compact /></td>
                    ))}
                    <td style={{ fontWeight: 600 }}><Money zar={r.totalRand} compact /></td>
                    <td>{Math.round(r.absenceShare * 100)}%</td>
                    <td><Money zar={c?.coverRand ?? 0} compact /></td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        <p className="card-note" style={{ marginTop: 12, marginBottom: 0 }}>
          Critical role call-in is the overtime the cover forecast needs in the next 14 days for the five critical roles, after spare people on the roster are used. It is not all absence cover. All overtime here is costed at{" "}
          <Money zar={rate} /> an hour, time and a half on a modelled rate, not a pay scale.
        </p>
      </div>

      <CurrencyNote />
      <div className="indicative long" style={{ marginTop: 18 }}>
        Modelled from directional assumptions on synthetic data. The split by cause is what a
        timesheet with an overtime reason code would give; the share of the bill that is
        addressable is the absence cover share only.
      </div>
    </div>
  );
}

function Tile({ label, value, unit }) {
  return (
    <div className="metric">
      <div className="metric-label">{label}</div>
      <div className="metric-value">{value}</div>
      {unit ? <div className="metric-unit">{unit}</div> : null}
    </div>
  );
}
