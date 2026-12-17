import Link from "next/link";
import { groupInt, hours, pct } from "@/modules/capacity/format";

/*
  Fatigue and hours of service: how duty length, rest between duties and night
  duty cost capacity and raise risk, by depot and by duty pattern, with the
  pairing check for the night proposal.

  Route groups only. Telematics events are counted per route group and never
  attached to a named driver. Sleep apnoea screening is shown as a share
  screened; who was screened and what was found stay with the clinic.
*/

export default function DutyHoursDriver({ feed, tenant }) {
  const f = feed.drivers.fatigue;
  const pc = f.pairing_check;
  const max = Math.max(...f.curve.map((c) => c.events), 0.01);
  const site = tenant.siteSingular;
  const Site = site[0].toUpperCase() + site.slice(1);

  return (
    <>
      <div className="cap-head">
        <div>
          <h1 className="cap-title">{tenant.driverLabel}</h1>
          <p className="cap-sub">
            How duty patterns cost capacity and raise risk · {feed.sites} {tenant.siteLabel.toLowerCase()} · last 4 weeks
          </p>
        </div>
      </div>

      <section aria-label="Fatigue summary" className="cap-tiles">
        <div className="cap-tile">
          <div className="cap-tile-label">Capacity lost to fatigue</div>
          <div className="cap-tile-value">{pct(f.share)}</div>
          <div className="cap-tile-foot">{groupInt(f.hours)} of {groupInt(f.planned_hours)} planned hours</div>
        </div>
        <div className="cap-tile">
          <div className="cap-tile-label">Rests under 10 hours</div>
          <div className="cap-tile-value">{groupInt(f.short_rests_28d)}</div>
          <div className="cap-tile-foot">between duties, in 28 days</div>
        </div>
        <div className="cap-tile">
          <div className="cap-tile-label">Duty hours at night</div>
          <div className="cap-tile-value">{pct(f.night_duty, 0)}</div>
          <div className="cap-tile-foot">between 22:00 and 06:00</div>
        </div>
        <div className="cap-tile">
          <div className="cap-tile-label">Sleep apnoea screening</div>
          <div className="cap-tile-value">{pct(f.screened, 0)}</div>
          <div className="cap-tile-foot">of drivers screened in 2 years</div>
        </div>
      </section>

      <section aria-labelledby="ho-curve" className="cap-panel">
        <div className="cap-panel-head">
          <h2 id="ho-curve">Risk climbs after the tenth hour on duty</h2>
          <span>Harsh braking and lane-departure events per 1,000 km, by hour into the duty period</span>
        </div>
        <div className="cap-bars is-tall" role="img"
          aria-label={f.curve.map((c) => `hour ${c.hour} ${c.events}`).join(", ")}>
          {f.curve.map((c) => (
            <div key={c.hour} className="cap-bar">
              <span className="cap-bar-value">{c.events.toFixed(2)}</span>
              <span className={"cap-bar-fill" + (c.hour > 10 ? " is-hot" : "")}
                style={{ height: `${Math.round((c.events / max) * 100)}%` }} />
              <span className="cap-bar-label">Hr {c.hour}</span>
            </div>
          ))}
        </div>
        <p className="cap-foot">
          Modelled from the same fatigue score that sets the fatigue loss in the capacity measure. A tenant&apos;s own duty
          logs and telematics replace it, counted per route group.
        </p>
      </section>

      <section aria-labelledby="ho-depots" className="cap-panel is-flush">
        <div className="cap-panel-head is-padded">
          <h2 id="ho-depots">By {site}</h2>
        </div>
        <div className="cap-scroll">
          <table className="cap-table">
            <thead>
              <tr>
                <th scope="col">{Site}</th>
                <th scope="col" className="num">Drivers</th>
                <th scope="col" className="num">Duties over 13 h</th>
                <th scope="col" className="num">Short rests</th>
                <th scope="col" className="num">Night duty</th>
                <th scope="col" className="num">Screened</th>
                <th scope="col" className="num">Fatigue loss</th>
              </tr>
            </thead>
            <tbody>
              {f.by_depot.map((d) => (
                <tr key={d.depot}>
                  <th scope="row">{d.depot}</th>
                  <td className="num">{d.drivers}</td>
                  <td className="num">{pct(d.duties_over_13h, 0)}</td>
                  <td className="num">{d.short_rests}</td>
                  <td className="num">{pct(d.night_duty, 0)}</td>
                  <td className={"num" + (d.screened < 0.7 ? " is-low" : "")}>{pct(d.screened, 0)}</td>
                  <td className="num strong">{pct(d.fatigue_loss)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="cap-foot">
          Short rests are rests under 10 hours between duties, in 28 days. Screened is the share of drivers with a sleep
          apnoea screen in the last 2 years.
        </p>
      </section>

      {pc ? (
        <section aria-labelledby="ho-check" className="cap-panel cap-check">
          <div className="cap-detail-kicker">Pairing check</div>
          <h2 id="ho-check" className="cap-h2">{pc.group}</h2>
          <table className="cap-compare">
            <thead>
              <tr><th scope="col" /><th scope="col">Now</th><th scope="col">Proposed</th></tr>
            </thead>
            <tbody>
              <tr><th scope="row">Rests under 10 h</th><td>{pc.now.rests_week} a week</td><td><strong>{pc.proposed.rests_week} a week</strong></td></tr>
              <tr><th scope="row">Nights in a row</th><td>{pc.now.nights_in_a_row}</td><td><strong>{pc.proposed.nights_in_a_row}</strong></td></tr>
              <tr><th scope="row">Events per 1,000 km</th><td>{pc.now.events}</td><td><strong>{pc.proposed.events}</strong></td></tr>
              <tr><th scope="row">Fatigue loss</th><td>{pct(pc.now.fatigue_loss)}</td><td><strong>{pct(pc.proposed.fatigue_loss)}</strong></td></tr>
            </tbody>
          </table>
          {pc.relief_drivers > 0 ? (
            <p className="cap-check-note">
              Fewer nights each means about {pc.relief_drivers} relief drivers on nights, drawn from the depot&apos;s relief pool.
            </p>
          ) : null}
          <div className="cap-check-foot">
            <span>Recovers <strong>+{hours(pc.recoverable_hours_month)} a month</strong></span>
            <Link href="/actions?action=open-fatigue-pairings" className="cap-button">Review in the control centre</Link>
          </div>
          <p className="cap-foot">
            Screening results stay with the clinic. Welo sees only how many drivers were screened, never who or what was found.
          </p>
        </section>
      ) : null}
    </>
  );
}
