import Link from "next/link";
import { groupInt, hours, pct } from "@/modules/capacity/format";

/*
  Workload strain: how overtime, backlog weeks and long runs of night shifts
  cost an office's capacity, by function, with the pattern check for the night
  proposal.

  Teams only. Strain is measured from schedules and overtime records, the same
  records a workforce management system already holds. No keystroke, screen,
  email or calendar data is used, and none is asked for.
*/

export default function StrainDriver({ feed, tenant }) {
  const f = feed.drivers.fatigue;
  const pc = f.pattern_check;
  const max = Math.max(...f.curve.map((c) => c.share || 0), 0.001);
  const site = tenant.siteSingular;
  const Site = site[0].toUpperCase() + site.slice(1);
  const group = tenant.groupLabel.toLowerCase();
  const free = f.night_teams.free_run;
  const nightFn = f.by_function.find((r) => r.run_unit === "nights");

  return (
    <>
      <div className="cap-head">
        <div>
          <h1 className="cap-title">{tenant.driverLabel}</h1>
          <p className="cap-sub">
            How overtime, backlog weeks and long runs of shifts cost capacity · {feed.sites}{" "}
            {tenant.siteLabel.toLowerCase()} · last 4 weeks
          </p>
        </div>
      </div>

      <section aria-label="Strain summary" className="cap-tiles">
        <div className="cap-tile">
          <div className="cap-tile-label">Capacity lost to strain</div>
          <div className="cap-tile-value">{pct(f.share)}</div>
          <div className="cap-tile-foot">{groupInt(f.hours)} of {groupInt(f.planned_hours)} planned hours</div>
        </div>
        <div className="cap-tile">
          <div className="cap-tile-label">Overtime per person</div>
          <div className="cap-tile-value">{f.overtime_week_h} h</div>
          <div className="cap-tile-foot">a week, across all {group}</div>
        </div>
        <div className="cap-tile">
          <div className="cap-tile-label">Backlog Saturdays</div>
          <div className="cap-tile-value">{f.backlog_saturdays ? f.backlog_saturdays.count : 0}</div>
          <div className="cap-tile-foot">
            {f.backlog_saturdays ? `worked by ${f.backlog_saturdays.function.toLowerCase()} ${group} in 4 weeks` : "in 4 weeks"}
          </div>
        </div>
        <div className="cap-tile">
          <div className="cap-tile-label">Night {group} over {free} nights in a row</div>
          <div className="cap-tile-value">{f.night_teams.over} of {f.night_teams.total}</div>
          <div className="cap-tile-foot">{nightFn ? nightFn.function : "night shifts"}</div>
        </div>
      </section>

      <section aria-labelledby="st-curve" className="cap-panel">
        <div className="cap-panel-head">
          <h2 id="st-curve">Strain loss rises with overtime</h2>
          <span>Capacity lost to strain, by a day {tenant.groupSingular}&apos;s average weekly overtime per person</span>
        </div>
        <div className="cap-bars is-tall" role="img"
          aria-label={f.curve.map((c) => `${c.label}: ${c.share == null ? `no ${group}` : pct(c.share)}`).join(", ")}>
          {f.curve.map((c, i) => (
            <div key={c.label} className="cap-bar">
              <span className="cap-bar-value">{c.share == null ? "none" : pct(c.share)}</span>
              <span className={"cap-bar-fill" + (i >= f.curve.length - 2 ? " is-hot" : "")}
                style={{ height: `${Math.round(((c.share || 0) / max) * 100)}%` }} />
              <span className="cap-bar-label">{c.label}<br />{c.teams} {c.teams === 1 ? tenant.groupSingular : group}</span>
            </div>
          ))}
        </div>
        <p className="cap-foot">
          Measured against cases handled per planned hour. Overtime and shift data come from the workforce management
          system only. Night {group} are left out of this chart: their runs of nights are checked below.
        </p>
      </section>

      <section aria-labelledby="st-fn" className="cap-panel is-flush">
        <div className="cap-panel-head is-padded">
          <h2 id="st-fn">By {site}</h2>
        </div>
        <div className="cap-scroll">
          <table className="cap-table">
            <thead>
              <tr>
                <th scope="col">{Site}</th>
                <th scope="col" className="num">{tenant.groupLabel}</th>
                <th scope="col" className="num">Overtime a week</th>
                <th scope="col" className="num">Saturdays</th>
                <th scope="col" className="num">Longest run</th>
                <th scope="col" className="num">Strain loss</th>
              </tr>
            </thead>
            <tbody>
              {f.by_function.map((r) => (
                <tr key={r.function}>
                  <th scope="row">{r.function}</th>
                  <td className="num">{r.teams}</td>
                  <td className={"num" + (r.overtime_week_h > 4 ? " is-low" : "")}>{r.overtime_week_h} h</td>
                  <td className="num">{r.saturdays}</td>
                  <td className={"num" + (r.run_unit === "nights" && r.longest_run > free ? " is-low" : "")}>
                    {r.longest_run} {r.run_unit}
                  </td>
                  <td className="num strong">{pct(r.strain_loss)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="cap-foot">
          Overtime is planned overtime per person, averaged over the {tenant.groupSingular}. Saturdays are backlog Saturdays
          worked in 4 weeks. Longest run is the most shifts worked in a row by any {tenant.groupSingular} in the {site}.
        </p>
      </section>

      {pc ? (
        <section aria-labelledby="st-check" className="cap-panel cap-check">
          <div className="cap-detail-kicker">Pattern check</div>
          <h2 id="st-check" className="cap-h2">{pc.group}</h2>
          <table className="cap-compare">
            <thead>
              <tr><th scope="col" /><th scope="col">Now</th><th scope="col">Proposed</th></tr>
            </thead>
            <tbody>
              <tr><th scope="row">Pattern</th><td>{pc.now.pattern}</td><td><strong>{pc.proposed.pattern}</strong></td></tr>
              <tr>
                <th scope="row">{tenant.groupLabel} over {free} nights</th>
                <td>{pc.now.over_free_run} of {pc.crews}</td>
                <td><strong>{pc.proposed.over_free_run}</strong></td>
              </tr>
              <tr>
                <th scope="row">Strain loss, {group} moved</th>
                <td>{pct(pc.now.moved_strain_loss)}</td>
                <td><strong>{pct(pc.proposed.moved_strain_loss)}</strong></td>
              </tr>
            </tbody>
          </table>
          {pc.relief_teams > 0 ? (
            <p className="cap-check-note">
              Needs {pc.relief_teams === 1 ? "one more rotating " + tenant.groupSingular : `${pc.relief_teams} more rotating ${group}`}
              {pc.relief_from ? `, cross-trained from ${pc.relief_from.replace(" \u00b7 ", " ").toLowerCase()}` : ""}.
            </p>
          ) : null}
          <div className="cap-check-foot">
            <span>Recovers <strong>+{hours(pc.recoverable_hours_month)} a month</strong></span>
            <Link href="/actions?action=open-strain-nights" className="cap-button">Send to the control centre</Link>
          </div>
          <p className="cap-foot">
            Strain is measured from schedules and overtime records. No keystroke, screen, email or calendar data is used.
          </p>
        </section>
      ) : null}
    </>
  );
}
