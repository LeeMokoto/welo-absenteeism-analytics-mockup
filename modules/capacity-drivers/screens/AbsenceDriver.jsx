import Link from "next/link";
import { dayShort, hours, pct } from "@/modules/capacity/format";

/*
  Absence as a capacity driver: how much it costs, when it rises, and which
  groups it is rising in. Crews and sites only. Causes by condition stay in
  occupational health's own screens, linked below for the roles that may see
  them.
*/

const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

function Spark({ values, max }) {
  const w = 160;
  const h = 34;
  const pts = values
    .map((v, i) => (v == null ? null : [(i / (values.length - 1)) * w, h - (v / max) * h]))
    .filter(Boolean);
  const last = pts[pts.length - 1];
  return (
    <svg width={w} height={h} viewBox={`0 0 ${w} ${h}`} aria-hidden="true" className="cap-spark">
      <polyline points={pts.map((p) => p.join(",")).join(" ")} fill="none" stroke="#C0392B" strokeWidth="2" />
      {last ? <circle cx={last[0]} cy={last[1]} r="3" fill="#C0392B" /> : null}
    </svg>
  );
}

export default function AbsenceDriver({ feed, tenant, modules }) {
  const a = feed.drivers.absence;
  const maxSite = Math.max(...a.by_site.flatMap((s) => s.values.filter((v) => v != null)), 0.01);
  const maxDay = Math.max(...a.weekday.filter((v) => v != null), 0.01);
  const group = tenant.groupLabel.toLowerCase();
  const sites = (tenant.siteLabel || "Sites").toLowerCase();
  const Site = (tenant.siteSingular || "site")[0].toUpperCase() + (tenant.siteSingular || "site").slice(1);
  // Who holds the causes: occupational health, or an office's wellbeing service.
  const holder = tenant.driverVariant === "strain" ? "the wellbeing service" : "occupational health";

  return (
    <>
      <div className="cap-head">
        <div>
          <h1 className="cap-title">Absence</h1>
          <p className="cap-sub">How absence costs capacity · all {sites} · last 4 weeks</p>
        </div>
      </div>

      <section aria-label="Absence summary" className="cap-tiles">
        <div className="cap-tile">
          <div className="cap-tile-label">Capacity lost to absence</div>
          <div className="cap-tile-value">{pct(a.share)}</div>
          <div className="cap-tile-foot">{hours(a.hours)} of planned time</div>
        </div>
        <div className="cap-tile">
          <div className="cap-tile-label">Sick leave</div>
          <div className="cap-tile-value">{pct(a.sick_share, 0)}</div>
          <div className="cap-tile-foot">of unplanned absence; the rest is {feed.notes?.absence_other || "other unplanned leave"}</div>
        </div>
        <div className="cap-tile">
          <div className="cap-tile-label">Mondays</div>
          <div className="cap-tile-value">+{pct(a.monday_uplift, 0)}</div>
          <div className="cap-tile-foot">absence against Tuesday to Friday</div>
        </div>
        <div className="cap-tile">
          <div className="cap-tile-label">After a public holiday</div>
          <div className="cap-tile-value">+{pct(a.return_uplift, 0)}</div>
          <div className="cap-tile-foot">on the first working day back, this year</div>
        </div>
      </section>

      <div className="cap-two">
        <section aria-labelledby="ab-sites" className="cap-panel is-flush">
          <div className="cap-panel-head is-padded">
            <h2 id="ab-sites">By {Site.toLowerCase()}, last 13 weeks</h2>
            <span>Share of planned time lost to absence, weekly</span>
          </div>
          <table className="cap-table" style={{ minWidth: 0 }}>
            <thead>
              <tr>
                <th scope="col">{Site}</th>
                <th scope="col">Trend</th>
                <th scope="col" className="num">Latest week</th>
              </tr>
            </thead>
            <tbody>
              {a.by_site.map((s) => (
                <tr key={s.site}>
                  <th scope="row">{s.site}</th>
                  <td><Spark values={s.values} max={maxSite} /></td>
                  <td className="num strong">{pct(s.values[s.values.length - 1])}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="cap-foot">Weeks ending {dayShort(a.weeks[0])} to {dayShort(a.weeks[a.weeks.length - 1])}.</p>
        </section>

        <section aria-labelledby="ab-week" className="cap-panel">
          <div className="cap-panel-head">
            <h2 id="ab-week">Through the week</h2>
            <span>Last 13 weeks</span>
          </div>
          <div className="cap-bars" role="img"
            aria-label={DAYS.map((d, i) => `${d} ${pct(a.weekday[i])}`).join(", ")}>
            {a.weekday.map((v, i) => (
              <div key={DAYS[i]} className="cap-bar">
                <span className="cap-bar-value">{pct(v)}</span>
                <span className={"cap-bar-fill" + (i === 0 ? " is-hot" : "")}
                  style={{ height: `${Math.round(((v || 0) / maxDay) * 100)}%` }} />
                <span className="cap-bar-label">{DAYS[i]}</span>
              </div>
            ))}
          </div>
        </section>
      </div>

      <section aria-labelledby="ab-rising" className="cap-panel is-flush">
        <div className="cap-panel-head is-padded">
          <h2 id="ab-rising">Where absence is rising</h2>
          <span>Last 3 weeks against the 8 before</span>
        </div>
        <table className="cap-table">
          <thead>
            <tr>
              <th scope="col">Group</th>
              <th scope="col" className="num">{tenant.groupLabel}</th>
              <th scope="col" className="num">Before</th>
              <th scope="col" className="num">Last 3 weeks</th>
              <th scope="col" className="num">Change</th>
            </tr>
          </thead>
          <tbody>
            {a.rising.map((r) => (
              <tr key={r.group}>
                <th scope="row">{r.group}</th>
                <td className="num">{r.crews}</td>
                <td className="num">{pct(r.before)}</td>
                <td className="num strong">{pct(r.now)}</td>
                <td className="num is-low">+{r.rise_points.toFixed(1)} pts</td>
              </tr>
            ))}
          </tbody>
        </table>
        <p className="cap-foot">
          Groups of {group} with {feed.suppression_threshold} or more people. A rise over three weeks can be
          noise; the control centre proposes an action only where the model expects it to recover time.
        </p>
      </section>

      <section className="cap-panel cap-note-panel">
        <div>
          <strong>Causes of absence</strong> are held by {holder}, at ICD-10 chapter level, and shown
          only to the roles that may see them.
        </div>
        {modules?.sickLeave ? <Link href="/sick-leave" className="cap-link">Open sick leave →</Link> : null}
      </section>
    </>
  );
}
