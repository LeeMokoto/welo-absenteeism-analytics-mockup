"use client";

import { useMemo, useState } from "react";
import { Money } from "@/components/platform/Currency";
import { COVER_HOURS, dayLabel, isWeekend } from "../model";

/*
  Crew and standby cover: region against date for the next two weeks.

  Operations' screen. A cell is as bad as the worst shift at any depot in the
  region that day; opening it lists the depots, shifts and roles that need
  cover, how each gets covered, and what to do where nothing is left. It never
  names a person and never says why anyone is off: the data it is handed does
  not carry either.
*/

const STATE = {
  covered: { label: "Covered", bg: "var(--low-soft)", fg: "var(--low)" },
  thin: { label: "Covered on overtime", bg: "var(--high-soft)", fg: "var(--high)" },
  short: { label: "Short of qualified cover", bg: "var(--critical)", fg: "#fff" },
};

function shortDate(iso) {
  const [wd, d] = dayLabel(iso).split(" ");
  return { wd, d };
}

export default function CoverScreen({ grid, dates, cover, rate }) {
  // Open on the first short cell, so the screen starts where the story does.
  const first = useMemo(() => {
    for (const r of grid) {
      const i = r.days.findIndex((d) => d.state === "short");
      if (i >= 0) return { region: r.key, day: i };
    }
    return { region: grid[0]?.key, day: 0 };
  }, [grid]);
  const [sel, setSel] = useState(first);

  const totals = cover.reduce(
    (a, c) => ({
      short: a.short + c.shortShifts,
      standby: a.standby + c.shortStandby,
      hours: a.hours + c.coverHours,
      rand: a.rand + c.coverRand,
    }),
    { short: 0, standby: 0, hours: 0, rand: 0 }
  );
  const overtimeShifts = grid.reduce((a, r) => a + r.thinShifts, 0);

  const region = grid.find((r) => r.key === sel.region);
  const day = region?.days[sel.day];

  return (
    <div>
      <div className="grid grid-4">
        <Tile label="Shifts short, next 14 days" value={totals.short} unit="No qualified cover left" />
        <Tile label="Standby nights short" value={totals.standby} unit="Faults wait longer" />
        <Tile label="Shifts covered on overtime" value={overtimeShifts} unit="Call-in or borrowed" />
        <Tile label="Cover overtime, next 14 days" value={<Money zar={totals.rand} compact />} unit={`${totals.hours} hours, modelled`} />
      </div>

      <div className="card section">
        <div className="card-title">Cover by region, next two weeks</div>
        <p className="card-note">
          Day work and the after-hours standby roster, across every depot in the region, for the
          critical roles: team leader, authorised operator, electrician, line mechanic and
          protection technician. Select a day to see which depots and roles need cover.
        </p>
        <div style={{ overflowX: "auto" }}>
          <table className="data" style={{ minWidth: 980, borderCollapse: "separate", borderSpacing: 3 }}>
            <thead>
              <tr>
                <th style={{ cursor: "default" }}>Region</th>
                {dates.map((iso) => {
                  const { wd, d } = shortDate(iso);
                  return (
                    <th
                      key={iso}
                      style={{ cursor: "default", padding: "6px 2px", textAlign: "center", color: isWeekend(iso) ? "var(--ink-faint)" : undefined }}
                    >
                      {wd}
                      <span style={{ display: "block", fontSize: 12, letterSpacing: 0 }}>{d}</span>
                    </th>
                  );
                })}
                <th style={{ cursor: "default" }}>Short</th>
                <th style={{ cursor: "default" }}>Overtime</th>
              </tr>
            </thead>
            <tbody>
              {grid.map((r) => {
                const c = cover.find((x) => x.key === r.key);
                return (
                  <tr key={r.key}>
                    <td style={{ whiteSpace: "nowrap" }}>
                      <strong style={{ fontWeight: 600 }}>{r.name}</strong>
                      <span className="caption" style={{ display: "block" }}>{r.depots.length} depots</span>
                    </td>
                    {r.days.map((d, i) => {
                      const s = STATE[d.state];
                      const active = sel.region === r.key && sel.day === i;
                      const shortRoles = d.needs.reduce((a, n) => a + n.roles.reduce((b, x) => b + x.short, 0), 0);
                      return (
                        <td key={d.date} style={{ padding: 0 }}>
                          <button
                            type="button"
                            onClick={() => setSel({ region: r.key, day: i })}
                            aria-pressed={active}
                            aria-label={`${r.name}, ${dayLabel(d.date)}: ${s.label}${d.storm ? ", thunderstorm warning" : ""}${d.outage ? ", planned substation outage" : ""}`}
                            title={`${dayLabel(d.date)}: ${s.label}${d.storm ? ". Thunderstorm warning" : ""}${d.outage ? ". Planned substation outage" : ""}`}
                            style={{
                              position: "relative",
                              width: "100%",
                              minWidth: 44,
                              height: 40,
                              border: d.outage ? "1.5px dashed var(--ink-soft)" : "1px solid transparent",
                              outline: active ? "2px solid var(--ink)" : "none",
                              outlineOffset: 1,
                              borderRadius: 6,
                              background: s.bg,
                              color: s.fg,
                              fontWeight: 600,
                              fontSize: 13,
                              cursor: "pointer",
                              fontVariantNumeric: "tabular-nums",
                            }}
                          >
                            {d.state === "short" ? shortRoles : ""}
                            {d.storm ? (
                              <span
                                aria-hidden
                                style={{
                                  position: "absolute",
                                  top: 4,
                                  right: 4,
                                  width: 7,
                                  height: 7,
                                  borderRadius: 999,
                                  background: d.state === "short" ? "#fff" : "var(--ink-soft)",
                                }}
                              />
                            ) : null}
                          </button>
                        </td>
                      );
                    })}
                    <td>{c?.shortShifts ?? 0}</td>
                    <td><Money zar={c?.coverRand ?? 0} compact /></td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        <Legend />
      </div>

      {region && day ? <DayDetail region={region} day={day} rate={rate} /> : null}

      <div className="indicative long" style={{ marginTop: 18 }}>
        Modelled from directional assumptions on synthetic data. Regions are named for the
        provinces they serve; depots, headcounts and every figure are illustrative. This screen
        shows roles and gaps only: it never shows who is off, or why.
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

function Legend() {
  const swatch = (bg, extra = {}) => ({
    display: "inline-block",
    width: 14,
    height: 14,
    borderRadius: 4,
    background: bg,
    verticalAlign: "-2px",
    marginRight: 6,
    ...extra,
  });
  return (
    <div className="caption" style={{ display: "flex", flexWrap: "wrap", gap: 18, marginTop: 14 }}>
      {Object.entries(STATE).map(([k, s]) => (
        <span key={k}>
          <span style={swatch(s.bg)} />
          {s.label}
        </span>
      ))}
      <span>
        <span style={swatch("var(--cream-2)", { border: "1.5px dashed var(--ink-soft)" })} />
        Planned substation outage
      </span>
      <span>
        <span style={swatch("var(--ink-soft)", { width: 7, height: 7, borderRadius: 999, verticalAlign: "1px" })} />
        Thunderstorm warning
      </span>
      <span>The figure in a red cell is the number of roles left short.</span>
    </div>
  );
}

function coverLine(r) {
  const parts = [];
  if (r.short) parts.push(`${r.short} short`);
  if (r.byCallIn) parts.push(`${r.byCallIn} called in on overtime`);
  if (r.byNeighbour) parts.push(`${r.byNeighbour} borrowed from ${r.lentBy.join(" and ")} on overtime`);
  return parts.join(", ");
}

function actionFor(need) {
  if (need.shift === "Standby") {
    return need.storm
      ? "Storm night, so neighbouring depots keep their own people. Ask the neighbouring region to extend its standby boundary for the night, or hold a day crew on overtime until the storm passes."
      : "Put a second name on the standby list for this night, or ask a neighbouring region to extend its standby boundary.";
  }
  return need.outage
    ? "The planned substation outage has the relief pool. Move non-urgent maintenance off this date, or bring the outage team back to the depot roster once switching is done."
    : "Hold a crew member over from the previous day on overtime, or move planned maintenance work off this date.";
}

function DayDetail({ region, day, rate }) {
  const hours = day.needs.reduce(
    (a, n) => a + n.roles.reduce((b, r) => b + (r.byCallIn + r.byNeighbour) * COVER_HOURS[n.shift], 0),
    0
  );
  return (
    <div className="card section">
      <div style={{ display: "flex", justifyContent: "space-between", gap: 16, flexWrap: "wrap", alignItems: "baseline" }}>
        <div className="card-title" style={{ marginBottom: 0 }}>
          {region.name}, {dayLabel(day.date)}
        </div>
        <div className="caption">
          {day.storm ? "Thunderstorm warning. " : ""}
          {day.outage && region.outage ? `Planned substation outage at ${region.outage.depot}. ` : ""}
          {hours ? (
            <>
              Overtime to cover this day: {hours} hours, <Money zar={hours * rate} />
            </>
          ) : null}
        </div>
      </div>

      {day.needs.length === 0 ? (
        <p className="card-note" style={{ marginTop: 12, marginBottom: 0 }}>
          Every depot in the region is covered from its own relief on this day, at no overtime.
        </p>
      ) : (
        <div style={{ marginTop: 14, display: "grid", gap: 12 }}>
          {day.needs.map((n) => (
            <div
              key={`${n.depot}-${n.shift}`}
              style={{
                borderLeft: `3px solid ${n.state === "short" ? "var(--critical)" : "var(--high)"}`,
                paddingLeft: 14,
              }}
            >
              <div style={{ fontWeight: 600, fontSize: 14 }}>
                {n.depot} depot, {n.shift === "Day" ? "day work" : "after-hours standby"}
              </div>
              <ul style={{ margin: "6px 0 0", paddingLeft: 18, fontSize: 13.5, color: "var(--ink-soft)" }}>
                {n.roles.map((r) => (
                  <li key={r.role}>
                    {r.label}: {coverLine(r)}
                  </li>
                ))}
              </ul>
              {n.state === "short" ? (
                <p style={{ margin: "8px 0 0", fontSize: 13.5 }}>
                  <span className="caption" style={{ marginRight: 8, color: "var(--critical)" }}>RELIEF ROSTER</span>
                  {actionFor(n)}
                </p>
              ) : null}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
