"use client";

import { useMemo, useState } from "react";
import Link from "next/link";
import { BANDS, LOSS_META, band, dayLabel, dayMonth, lossLabel, pct } from "../format";

/*
  Productive capacity by group and day: crews, field blocks, depots or teams,
  in the tenant's own word.

  Each cell is one group's capacity on one day, and a blank cell is a day the
  group was not rostered. Selecting a group shows its loss split, what is
  driving it and a suggested response. A group under the suppression
  threshold arrives from the feed with its name and pattern only, so this
  screen has nothing to show for it but the fact that it is suppressed.
*/

const DETAIL_LOSSES = ["absence", "fatigue", "heat", "presenteeism", "disruption"];

export default function GroupsScreen({ feed, tenant, initialSite = null }) {
  const sites = feed.groups.sites;
  const days = feed.groups.days;
  const threshold = feed.suppression_threshold;
  const group = tenant.groupLabel;
  const singular = tenant.groupSingular;

  const [siteKey, setSiteKey] = useState(
    sites.some((s) => s.key === initialSite) ? initialSite : sites[0].key
  );
  const site = sites.find((s) => s.key === siteKey);
  // Worst first, so the groups that need attention are at the top of a long
  // list and the one selected by default is beside its detail. Suppressed
  // groups go last: they have no figure to rank by.
  const ordered = useMemo(
    () => [
      ...site.crews.filter((c) => !c.suppressed).sort((a, b) => a.capacity_ratio - b.capacity_ratio),
      ...site.crews.filter((c) => c.suppressed),
    ],
    [site]
  );
  const shown = ordered.filter((c) => !c.suppressed);
  const lowest = shown[0] || null;
  const [picked, setPicked] = useState(null);
  const sel = shown.find((c) => c.name === picked) || lowest;
  const measured = DETAIL_LOSSES.filter((k) => (feed.drivers_measured || []).includes(k));
  const maxLoss = sel ? Math.max(...measured.map((k) => sel.losses[k] || 0), 0.0001) : 1;

  return (
    <>
      <div className="cap-head">
        <div>
          <Link href="/capacity" className="cap-link">← Overview</Link>
          <h1 className="cap-title" style={{ marginTop: 6 }}>{group} · {site.name}</h1>
          <p className="cap-sub">
            Daily productive capacity per {singular}, {dayMonth(days[0])} to {dayMonth(days[days.length - 1])}
          </p>
        </div>
        <label className="cap-select">
          {tenant.siteSingular[0].toUpperCase() + tenant.siteSingular.slice(1)}
          <select
            value={siteKey}
            onChange={(e) => {
              setSiteKey(e.target.value);
              setPicked(null);
            }}
          >
            {sites.map((s) => (
              <option key={s.key} value={s.key}>{s.name}</option>
            ))}
          </select>
        </label>
      </div>

      <div className="cap-groups">
        <section aria-labelledby="cap-grid" className="cap-panel">
          <div className="cap-panel-head">
            <h2 id="cap-grid">Capacity by {singular} and day, lowest first</h2>
            <div className="cap-legend">
              {BANDS.map((b) => (
                <span key={b.label}><span className="cap-swatch" style={{ background: b.color }} />{b.label}</span>
              ))}
              <span><span className="cap-swatch is-off" />not rostered</span>
            </div>
          </div>

          <div className="cap-grid" style={{ "--days": days.length }}>
            <div className="cap-grid-row is-head">
              <span className="cap-grid-name">{singular[0].toUpperCase() + singular.slice(1)}</span>
              {days.map((d) => (
                <span key={d} className="cap-grid-day" title={dayLabel(d)}>{Number(d.slice(8))}</span>
              ))}
              <span className="cap-grid-avg">Avg</span>
            </div>
            {ordered.map((c) =>
              c.suppressed ? (
                <div key={c.name} className="cap-grid-row is-suppressed">
                  <span className="cap-grid-name"><strong>{c.name}</strong><span>{c.pattern}</span></span>
                  <span className="cap-grid-note">Fewer than {threshold} people · suppressed</span>
                </div>
              ) : (
                <button
                  key={c.name}
                  type="button"
                  className="cap-grid-row"
                  aria-pressed={sel?.name === c.name}
                  onClick={() => setPicked(c.name)}
                >
                  <span className="cap-grid-name"><strong>{c.name}</strong><span>{c.pattern}</span></span>
                  {c.cells.map((v, i) => {
                    const b = band(v);
                    return (
                      <span
                        key={days[i]}
                        className={"cap-cell" + (b ? "" : " is-off")}
                        style={b ? { background: b.color } : undefined}
                        title={`${dayLabel(days[i])}: ${v == null ? "not rostered" : pct(v)}`}
                      />
                    );
                  })}
                  <span className={"cap-grid-avg" + (c.capacity_ratio < feed.target_ratio ? " is-low" : "")}>
                    {pct(c.capacity_ratio)}
                  </span>
                </button>
              )
            )}
          </div>
          <p className="cap-foot">
            {site.name}: {pct(site.capacity_ratio)} over these 14 days, across the {shown.length}{" "}
            {group.toLowerCase()} with {threshold} or more people. Select a {singular} for its detail.
          </p>
        </section>

        {sel ? (
          <aside aria-labelledby="cap-detail" className="cap-panel cap-detail">
            <div>
              <div className="cap-detail-kicker">Selected {singular}</div>
              <h2 id="cap-detail">{sel.name}</h2>
              <p className="cap-sub">
                {sel.pattern}{sel.unit ? ` · ${sel.unit}` : ""} · {sel.size} people
              </p>
            </div>
            <div className="cap-detail-big">
              <span className={sel.capacity_ratio < feed.target_ratio ? "is-low" : ""}>{pct(sel.capacity_ratio)}</span>
              capacity, 14 days
            </div>
            {sel.events_per_1000km != null ? (
              <div className="cap-detail-big">
                <span>{sel.events_per_1000km}</span>
                events per 1,000 km
              </div>
            ) : null}
            <div className="cap-detail-losses">
              {measured.map((k) => (
                <div key={k}>
                  <div className="cap-detail-loss">
                    <span>{lossLabel(k, tenant)}{LOSS_META[k].operational ? " (not health)" : ""}</span>
                    <strong>{pct(sel.losses[k])}</strong>
                  </div>
                  <div className="cap-meter">
                    <div style={{ width: `${Math.round(((sel.losses[k] || 0) / maxLoss) * 100)}%`, background: LOSS_META[k].color }} />
                  </div>
                </div>
              ))}
            </div>
            <div className="cap-detail-why">
              <div className="cap-detail-kicker">What is driving it</div>
              <div>{sel.why}</div>
            </div>
            {sel.action !== "No action needed" ? (
              <Link href="/actions" className="cap-button">{sel.action}</Link>
            ) : (
              <div className="cap-sub">No action needed</div>
            )}
            <p className="cap-foot">
              Figures are for the {singular} as a group. Who was absent or reported impairment is never shown here
              {sel.events_per_1000km != null ? ", and telematics events are never attached to a named driver" : ""}.
            </p>
          </aside>
        ) : null}
      </div>
    </>
  );
}
