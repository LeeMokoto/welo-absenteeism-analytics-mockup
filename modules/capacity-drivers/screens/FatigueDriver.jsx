import Link from "next/link";
import { groupInt, hours, pct } from "@/modules/capacity/format";

/*
  Fatigue and rosters: how roster patterns cost capacity, and the roster
  change the control centre is proposing. Crew level throughout, and scored
  from roster patterns, so nothing here comes from a person's own sleep or
  health records.
*/

export default function FatigueDriver({ feed, tenant }) {
  const f = feed.drivers.fatigue;
  const rc = f.roster_check;
  const curve = f.curve;
  const maxLoss = Math.max(...curve.map((c) => c.loss), 0.01);
  // Where the loss starts to climb: the first night clearly above the first.
  const base = curve[0]?.loss || 0;
  const turn = curve.find((c) => c.loss > base * 1.25);
  const curveTitle = turn
    ? `Loss rises after night ${turn.night - 1} in a row`
    : "Loss per shift by night in a row";
  const singular = tenant.groupSingular;

  return (
    <>
      <div className="cap-head">
        <div>
          <h1 className="cap-title">{tenant.driverLabel}</h1>
          <p className="cap-sub">How roster patterns cost capacity · all sites · last 4 weeks</p>
        </div>
      </div>

      <section aria-label="Fatigue summary" className="cap-tiles">
        <div className="cap-tile">
          <div className="cap-tile-label">Capacity lost to fatigue</div>
          <div className="cap-tile-value">{pct(f.share)}</div>
          <div className="cap-tile-foot">{groupInt(f.hours)} of {groupInt(f.planned_hours)} planned hours</div>
        </div>
        <div className="cap-tile">
          <div className="cap-tile-label">{tenant.groupLabel} over the fatigue threshold</div>
          <div className="cap-tile-value">{f.crews_over_threshold}</div>
          <div className="cap-tile-foot">of {f.crews_reportable}, losing more than {pct(f.threshold)}</div>
        </div>
        <div className="cap-tile">
          <div className="cap-tile-label">Short rests under 12 hours</div>
          <div className="cap-tile-value">{groupInt(f.short_rests_28d)}</div>
          <div className="cap-tile-foot">{singular} shifts in 28 days</div>
        </div>
        <div className="cap-tile">
          <div className="cap-tile-label">Longest night run</div>
          <div className="cap-tile-value">{f.longest_night_run} nights</div>
          <div className="cap-tile-foot">{f.longest_run_crews}</div>
        </div>
      </section>

      <section aria-labelledby="fa-curve" className="cap-panel">
        <div className="cap-panel-head">
          <h2 id="fa-curve">{curveTitle}</h2>
          <span>Capacity lost to fatigue per shift, by how many nights the {singular} has worked in a row</span>
        </div>
        <div className="cap-bars is-tall" role="img"
          aria-label={curve.map((c) => `night ${c.night} ${pct(c.loss)}`).join(", ")}>
          {curve.map((c) => (
            <div key={c.night} className="cap-bar">
              <span className="cap-bar-value">{pct(c.loss)}</span>
              <span className={"cap-bar-fill" + (turn && c.night >= turn.night ? " is-hot" : "")}
                style={{ height: `${Math.round((c.loss / maxLoss) * 100)}%` }} />
              <span className="cap-bar-label">Night {c.night}</span>
            </div>
          ))}
        </div>
        <p className="cap-foot">
          From the last 13 weeks of night shifts, using the fatigue cost estimated from these {tenant.groupLabel.toLowerCase()}&apos;
          output. Later nights are worked only by {tenant.groupLabel.toLowerCase()} on long runs, which also start from a
          higher level.
        </p>
      </section>

      <section aria-labelledby="fa-patterns" className="cap-panel is-flush">
        <div className="cap-panel-head is-padded">
          <h2 id="fa-patterns">By roster pattern</h2>
        </div>
        <div className="cap-scroll">
          <table className="cap-table">
            <thead>
              <tr>
                <th scope="col">Pattern</th>
                <th scope="col" className="num">{tenant.groupLabel}</th>
                <th scope="col" className="num">Short rests</th>
                <th scope="col" className="num">Late finishes</th>
                <th scope="col" className="num">Longest run</th>
                <th scope="col" className="num">Fatigue loss</th>
              </tr>
            </thead>
            <tbody>
              {f.patterns.map((p) => (
                <tr key={p.pattern}>
                  <th scope="row">{p.pattern}</th>
                  <td className="num">{p.crews}</td>
                  <td className="num">{p.short_rests.toFixed(1)}</td>
                  <td className="num">{pct(p.late_finishes, 0)}</td>
                  <td className="num">{p.longest_run}</td>
                  <td className={"num strong" + (p.fatigue_loss > f.threshold ? " is-low" : "")}>{pct(p.fatigue_loss)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="cap-foot">
          Short rests are per {singular} per 28 days. Late finishes are shifts ending at or after 22:00.
        </p>
      </section>

      {rc ? (
        <section aria-labelledby="fa-check" className="cap-panel cap-check">
          <div className="cap-detail-kicker">Roster check</div>
          <h2 id="fa-check" className="cap-h2">{rc.group}</h2>
          <table className="cap-compare">
            <thead>
              <tr><th scope="col" /><th scope="col">Now</th><th scope="col">Proposed</th></tr>
            </thead>
            <tbody>
              <tr><th scope="row">Pattern</th><td>{rc.now.pattern}</td><td><strong>{rc.proposed.pattern}</strong></td></tr>
              <tr><th scope="row">Short rests</th><td>{rc.now.short_rests.toFixed(1)} each</td><td><strong>{rc.proposed.short_rests.toFixed(1)}</strong></td></tr>
              <tr><th scope="row">Longest night run</th><td>{rc.now.longest_run}</td><td><strong>{rc.proposed.longest_run}</strong></td></tr>
              <tr><th scope="row">Fatigue loss</th><td>{pct(rc.now.fatigue_loss)}</td><td><strong>{pct(rc.proposed.fatigue_loss)}</strong></td></tr>
            </tbody>
          </table>
          {rc.extra_crews_needed > 0 ? (
            <p className="cap-check-note">
              Working fewer nights each, these {rc.crews} {tenant.groupLabel.toLowerCase()} need about{" "}
              {rc.extra_crews_needed} more on the rotation to keep every night covered.
            </p>
          ) : null}
          <div className="cap-check-foot">
            <span>Recovers <strong>+{hours(rc.recoverable_hours_month)} a month</strong></span>
            <Link href="/actions?action=open-fatigue" className="cap-button">Review in the control centre</Link>
          </div>
          <p className="cap-foot">
            Fatigue here is scored at {singular} level from roster patterns. Nothing on this page comes from anyone&apos;s
            own sleep or health records.
          </p>
        </section>
      ) : null}
    </>
  );
}
