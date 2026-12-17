import { Money } from "@/components/platform/Currency";
import { dayMonth, groupInt, hours, pct } from "@/modules/capacity/format";

/*
  Capacity recovered: what completed actions actually returned, measured
  against comparison crews in the same department that no action touched.

  Crews are fixed at the start, so the same groups are compared before and
  after, and the comparison removes season and anything that moved every
  site. A result counts only when its whole interval is above zero; an
  inconclusive one is shown, and not counted.
*/

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

function Chart({ s }) {
  const w = 720;
  const h = 220;
  const pad = { l: 44, r: 16, t: 12, b: 28 };
  const vals = [...s.target, ...s.comparison].filter((v) => v != null);
  const top = Math.ceil(Math.max(...vals) * 100 + 0.5) / 100;
  const bottom = Math.floor(Math.min(...vals) * 100 - 0.5) / 100;
  const x = (i) => pad.l + (i / (s.months.length - 1)) * (w - pad.l - pad.r);
  const y = (v) => pad.t + ((top - v) / (top - bottom)) * (h - pad.t - pad.b);
  const line = (arr) => arr.map((v, i) => (v == null ? null : `${x(i)},${y(v)}`)).filter(Boolean).join(" ");
  const si = s.months.indexOf(s.start_month);
  return (
    <svg viewBox={`0 0 ${w} ${h}`} className="cap-line" role="img"
      aria-label={`${s.target_label} against ${s.comparison_label}, monthly productive capacity`}>
      {[top, (top + bottom) / 2, bottom].map((v) => (
        <g key={v}>
          <line x1={pad.l} x2={w - pad.r} y1={y(v)} y2={y(v)} stroke="#F0EBE2" />
          <text x={pad.l - 8} y={y(v) + 4} textAnchor="end" fontSize="11" fill="#5E5E5E">{pct(v, 0)}</text>
        </g>
      ))}
      {si >= 0 ? (
        <g>
          <line x1={x(si)} x2={x(si)} y1={pad.t} y2={h - pad.b} stroke="#0D0D0D" strokeDasharray="4 4" />
          <text x={x(si) + 6} y={pad.t + 10} fontSize="11" fill="#0D0D0D">Change starts</text>
        </g>
      ) : null}
      <polyline points={line(s.comparison)} fill="none" stroke="#B9B2A8" strokeWidth="2.5" />
      <polyline points={line(s.target)} fill="none" stroke="#C0392B" strokeWidth="2.5" />
      {s.target.map((v, i) => (v == null ? null : <circle key={i} cx={x(i)} cy={y(v)} r="3.5" fill="#C0392B" />))}
      {s.months.map((m, i) => (
        <text key={m + i} x={x(i)} y={h - 8} textAnchor="middle" fontSize="11" fill="#5E5E5E">{m}</text>
      ))}
    </svg>
  );
}

export default function RecoveredScreen({ feed, tenant }) {
  const r = feed.recovered;
  const s = r.series;
  const featured = s ? r.actions.find((a) => a.key === s.key) : null;
  const since = r.since ? MONTHS[Number(r.since.slice(5, 7)) - 1] : null;
  const month = (iso) => MONTHS[Number(iso.slice(5, 7)) - 1];
  const group = tenant.groupLabel.toLowerCase();

  return (
    <>
      <div className="cap-head">
        <div>
          <h1 className="cap-title">Capacity recovered</h1>
          <p className="cap-sub">
            What completed actions actually returned, measured against comparison {group}
            {since ? ` · since ${since}` : ""}
          </p>
        </div>
      </div>

      <section aria-label="Recovered summary" className="cap-tiles">
        <div className="cap-tile">
          <div className="cap-tile-label">Hours recovered</div>
          <div className="cap-tile-value">{hours(r.hours_recovered)}</div>
          <div className="cap-tile-foot">from confirmed results only</div>
        </div>
        <div className="cap-tile">
          <div className="cap-tile-label">Value</div>
          <div className="cap-tile-value"><Money zar={r.value_rand} compact /></div>
          <div className="cap-tile-foot">at <Money zar={feed.cost_per_hour_rand} /> {feed.cost_basis || "per loaded hour"}</div>
        </div>
        <div className="cap-tile">
          <div className="cap-tile-label">Actions measured</div>
          <div className="cap-tile-value">{r.confirmed} of {r.measured}</div>
          <div className="cap-tile-foot">
            confirmed; {r.inconclusive} inconclusive{r.worse ? `; ${r.worse} worse` : ""}
          </div>
        </div>
        <div className="cap-tile">
          <div className="cap-tile-label">Still measuring</div>
          <div className="cap-tile-value">{r.measuring}</div>
          <div className="cap-tile-foot">{r.first_read ? `first read on ${dayMonth(r.first_read)}` : "none"}</div>
        </div>
      </section>

      {s && featured ? (
        <section aria-labelledby="re-chart" className="cap-panel">
          <div className="cap-panel-head">
            <h2 id="re-chart">
              {featured.title}: about {featured.difference_points.toFixed(1)} points gained against comparison {group}
            </h2>
          </div>
          <p className="cap-sub" style={{ marginTop: -8 }}>
            Monthly productive capacity, {s.target_label} against {s.comparison_label}
          </p>
          <div className="cap-legend">
            <span><span className="cap-swatch" style={{ background: "#C0392B" }} />{s.target_label}</span>
            <span><span className="cap-swatch" style={{ background: "#B9B2A8" }} />Comparison {group}</span>
          </div>
          <Chart s={s} />
          <p className="cap-foot">
            {tenant.groupLabel} are fixed at the start, so the same groups are compared before and after. The comparison
            removes season and anything that moved every {tenant.siteSingular}.
          </p>
        </section>
      ) : null}

      <section aria-labelledby="re-results" className="cap-panel is-flush">
        <div className="cap-panel-head is-padded">
          <h2 id="re-results">Measured actions</h2>
        </div>
        <div className="cap-scroll">
          <table className="cap-table">
            <thead>
              <tr>
                <th scope="col">Action</th>
                <th scope="col">Started</th>
                <th scope="col" className="num">{tenant.groupLabel}</th>
                <th scope="col" className="num">Expected a month</th>
                <th scope="col" className="num">Measured a month</th>
                <th scope="col" className="num">Range</th>
                <th scope="col">Result</th>
              </tr>
            </thead>
            <tbody>
              {r.actions.map((a) => (
                <tr key={a.key}>
                  <th scope="row">{a.title}</th>
                  <td>{month(a.start)}</td>
                  <td className="num">{a.crews}</td>
                  <td className="num">{hours(a.expected_hours_month)}</td>
                  <td className="num strong">{a.measured_hours_month != null ? hours(a.measured_hours_month) : "Measuring"}</td>
                  <td className="num">
                    {a.measured_range
                      ? `${groupInt(a.measured_range[0])} to ${hours(a.measured_range[1])}`
                      : `first read ${dayMonth(a.first_read)}`}
                  </td>
                  <td><span className={`cap-status is-${a.result.toLowerCase()}`}>{a.result}</span></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="cap-foot">
          A result is confirmed only when its whole range is above zero, and marked worse only when its whole range is
          below. Inconclusive results are not counted in hours recovered. Expected figures were priced at the start by running the model with and without the change.
        </p>
      </section>
    </>
  );
}
