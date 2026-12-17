"use client";

import { useState } from "react";
import Link from "next/link";
import { dayLabel, dayMonth, dayShort, groupInt, pct, weekday } from "../format";

/*
  The capacity forecast: the next 14 days, by site, as planned and with the
  open actions applied from the day they start.

  The dot is the forecast and the line is the likely range (10th to 90th
  percentile of the simulated days). Public holidays are shaded because their
  rosters are reduced. The pressure points are the site-days below target, as
  planned, with the loss that pushes each one down and a response.
*/

export default function ForecastScreen({ feed, tenant }) {
  const fc = feed.forecast;
  const target = fc.target;
  const [siteKey, setSiteKey] = useState("all");
  const [withActions, setWithActions] = useState(false);
  const site = fc.sites[siteKey];
  const series = withActions ? site.with_actions : site.planned;

  // A rest day (nothing rostered) has no forecast and is left out of the figures.
  const worked = series.filter((p) => p.ratio != null);
  const ratios = series.map((p) => p.ratio);
  const totalPlanned = worked.reduce((a, p) => a + p.planned_hours, 0);
  const avg = worked.reduce((a, p) => a + p.ratio * p.planned_hours, 0) / (totalPlanned || 1);
  const below = worked.filter((p) => p.ratio < target).length;
  const short = worked.reduce((a, p) => a + Math.max(0, target - p.ratio) * p.planned_hours, 0);
  const lowest = Math.min(...worked.map((p) => p.ratio));
  const wi = ratios.indexOf(lowest);

  // The scale covers every site and both scenarios, so switching does not rescale.
  const all = Object.values(fc.sites).flatMap((s) => [...s.planned, ...s.with_actions]).filter((p) => p.ratio != null);
  const top = Math.ceil(Math.max(...all.map((p) => p.high), target) * 100 + 1) / 100;
  const bottom = Math.floor(Math.min(...all.map((p) => p.low), target) * 100 - 1) / 100;
  const y = (v) => `${((top - v) / (top - bottom)) * 100}%`;
  const mid = (top + bottom) / 2;

  const siteKeys = ["all", ...Object.keys(fc.sites).filter((k) => k !== "all")];

  return (
    <>
      <div className="cap-head">
        <div>
          <h1 className="cap-title">Capacity forecast</h1>
          <p className="cap-sub">
            Next 14 days, {dayMonth(fc.start)} to {dayMonth(fc.end)} · from rosters, absence trends and the{" "}
            {feed.drivers?.heat ? "heat outlook" : tenant?.driverVariant === "strain" ? "strain model" : "fatigue model"}
          </p>
        </div>
        <div className="cap-toggle" role="group" aria-label="Scenario">
          <button type="button" aria-pressed={!withActions} onClick={() => setWithActions(false)}>As planned</button>
          <button type="button" aria-pressed={withActions} onClick={() => setWithActions(true)}>With open actions</button>
        </div>
      </div>

      <div className="cap-chips" role="group" aria-label={tenant.siteSingular || "site"}>
        {siteKeys.map((k) => (
          <button key={k} type="button" aria-pressed={siteKey === k} onClick={() => setSiteKey(k)}>
            {k === "all" ? `All ${(tenant.siteLabel || "Sites").toLowerCase()}` : fc.sites[k].name}
          </button>
        ))}
      </div>

      <section aria-label="Forecast summary" className="cap-tiles">
        <div className="cap-tile">
          <div className="cap-tile-label">Average forecast capacity</div>
          <div className="cap-tile-value">{pct(avg)}</div>
          <div className="cap-tile-foot">target {pct(target, 0)}</div>
        </div>
        <div className="cap-tile">
          <div className="cap-tile-label">Days below target</div>
          <div className="cap-tile-value">{below}</div>
          <div className="cap-tile-foot">of {worked.length} working days</div>
        </div>
        <div className="cap-tile">
          <div className="cap-tile-label">Hours short of target</div>
          <div className="cap-tile-value">{groupInt(short)} h</div>
          <div className="cap-tile-foot">cover to arrange or accept</div>
        </div>
        <div className="cap-tile">
          <div className="cap-tile-label">Lowest day</div>
          <div className="cap-tile-value">{pct(ratios[wi])}</div>
          <div className="cap-tile-foot">{dayLabel(fc.days[wi].date)}</div>
        </div>
      </section>

      <section aria-labelledby="cap-chart" className="cap-panel">
        <div className="cap-panel-head">
          <h2 id="cap-chart">
            {siteKey === "all" ? `All ${(tenant.siteLabel || "Sites").toLowerCase()}` : site.name} · daily forecast capacity
          </h2>
          <span>Dot is the forecast, line is the likely range</span>
        </div>
        <div className="cap-chart">
          <div className="cap-chart-axis" aria-hidden="true">
            <span style={{ top: "0%" }}>{pct(top, 0)}</span>
            <span style={{ top: "50%" }}>{pct(mid, 0)}</span>
            <span style={{ top: "100%" }}>{pct(bottom, 0)}</span>
          </div>
          <div className="cap-chart-plot">
            <div className="cap-chart-target" style={{ top: y(target) }}>
              <span>Target {pct(target, 0)}</span>
            </div>
            {series.map((p, i) => {
              const d = fc.days[i];
              if (p.ratio == null) {
                return <div key={d.date} className="cap-chart-day is-rest" title={`${dayLabel(d.date)}: no shifts`} />;
              }
              const low = p.ratio < target;
              return (
                <div
                  key={d.date}
                  className={"cap-chart-day" + (d.holiday ? " is-holiday" : "")}
                  title={`${dayLabel(d.date)}: ${pct(p.ratio)} (range ${pct(p.low)} to ${pct(p.high)})`}
                >
                  <span className="cap-chart-range" style={{ top: y(p.high), bottom: `calc(100% - ${y(p.low)})` }} />
                  <span className={"cap-chart-dot" + (low ? " is-low" : "")} style={{ top: y(p.ratio) }} />
                </div>
              );
            })}
          </div>
          <div className="cap-chart-labels">
            {fc.days.map((d) => (
              <span key={d.date}><strong>{weekday(d.date)}</strong>{dayShort(d.date)}</span>
            ))}
          </div>
        </div>
        <p className="cap-foot">
          Shaded days are public holidays with reduced rosters; hatched days have no shifts. Red dots fall below target.
          {withActions ? ` The open actions apply from ${dayLabel(fc.actions_from)}.` : ""}
        </p>
      </section>

      <section aria-labelledby="cap-pressure" className="cap-panel is-flush">
        <div className="cap-panel-head is-padded">
          <h2 id="cap-pressure">Pressure points, as planned</h2>
        </div>
        <div className="cap-scroll">
          <table className="cap-table">
            <thead>
              <tr>
                <th scope="col">Day</th>
                <th scope="col">{(tenant.siteSingular || "site")[0].toUpperCase() + (tenant.siteSingular || "site").slice(1)}</th>
                <th scope="col" className="num">Forecast</th>
                <th scope="col" className="num">Short by</th>
                <th scope="col">Main driver</th>
                <th scope="col">Suggested response</th>
              </tr>
            </thead>
            <tbody>
              {fc.pressure_points.map((p) => (
                <tr key={p.date + p.site}>
                  <th scope="row">{dayLabel(p.date)}</th>
                  <td>{p.site}</td>
                  <td className="num strong is-low">{pct(p.ratio)}</td>
                  <td className="num">{groupInt(p.short_hours)} h</td>
                  <td>{p.driver}</td>
                  <td><Link href="/actions" className="cap-link">{p.response}</Link></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {feed.synthetic && !tenant.quietNotes ? (
          <p className="cap-foot">
            Forecast from {groupInt(fc.draws)} simulated runs of the next 14 days on synthetic rosters and absence rates.
          </p>
        ) : null}
      </section>
    </>
  );
}
