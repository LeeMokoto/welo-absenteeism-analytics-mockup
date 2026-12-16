import Link from "next/link";
import { dayLabel, dayMonth, pct, temp, weekdayLong } from "@/modules/capacity/format";

/*
  Heat and acclimatization: the hottest day in the coming week at the ranch
  that loses most to heat, hour by hour against both shift windows, and the
  crews still acclimatizing. Crew level throughout. Hours plans are set per
  crew; nothing here sets or adjusts a person's piece-rate target.
*/

// WBGT bands, in Celsius, the same cut points as the canvas (80, 85 and 87 F).
const BANDS = [
  { max: 26.67, color: "#F4EFE7", imperial: "under 80\u00b0F", metric: "under 26.7\u00b0C" },
  { max: 29.44, color: "#F0B2A6", imperial: "80 to 84\u00b0F", metric: "26.7 to 29.4\u00b0C" },
  { max: 30.56, color: "#D9695A", imperial: "85 to 86\u00b0F", metric: "29.4 to 30.6\u00b0C" },
  { max: Infinity, color: "#9E2A1E", imperial: "87\u00b0F and up", metric: "30.6\u00b0C and up" },
];
const bandOf = (c) => BANDS.find((b) => c < b.max);

function Window({ start, hours, hourly }) {
  // Position of the shift window over the hour strip (04:00 to 18:00).
  const first = hourly[0].hour;
  const span = hourly.length;
  const left = ((start - first) / span) * 100;
  const width = (hours / span) * 100;
  return <span className="heat-window" style={{ left: `${left}%`, width: `${width}%` }} />;
}

export default function HeatDriver({ feed, tenant }) {
  const h = feed.drivers.heat;
  const hot = h.hottest;
  const w = h.windows;
  const units = tenant.units;
  const recovers = (hot.loss_standard - hot.loss_early) * 100;
  const firstDay = h.focus_days[0]?.date;

  return (
    <>
      <div className="cap-head">
        <div>
          <h1 className="cap-title">Heat and acclimatization</h1>
          <p className="cap-sub">
            {h.focus_ranch} · {weekdayLong(hot.date)} {dayMonth(hot.date)} is the hottest day this week
          </p>
        </div>
      </div>

      {feed.weather_source === "modelled" && !tenant.quietNotes ? (
        <div className="demo-note indicative">
          Weather is modelled for a valley harvest, not observed. The loss per degree is fitted on this tenant&apos;s
          synthetic output.
        </div>
      ) : null}

      <section aria-label="Heat summary" className="cap-tiles">
        <div className="cap-tile">
          <div className="cap-tile-label">Expected heat loss, {dayLabel(hot.date)}</div>
          <div className="cap-tile-value">{pct(hot.loss_standard)}</div>
          <div className="cap-tile-foot">on the {w.standard.slice(0, 5)} start</div>
        </div>
        <div className="cap-tile">
          <div className="cap-tile-label">Shift hours at or above {temp(29.44, units)} WBGT</div>
          <div className="cap-tile-value">{hot.hours_above_85} h</div>
          <div className="cap-tile-foot">{hot.above_from ? `${hot.above_from} to ${hot.above_to}` : "none"}</div>
        </div>
        <div className="cap-tile">
          <div className="cap-tile-label">Crews still acclimatizing</div>
          <div className="cap-tile-value">{hot.crews_acclimatizing}</div>
          <div className="cap-tile-foot">in their first 5 days at {h.focus_ranch}</div>
        </div>
        <div className="cap-tile is-dark">
          <div className="cap-tile-label">Early start recovers</div>
          <div className="cap-tile-value">{recovers.toFixed(1)} pts</div>
          <div className="cap-tile-foot">{pct(hot.loss_standard)} loss falls to {pct(hot.loss_early)}</div>
        </div>
      </section>

      <section aria-labelledby="he-day" className="cap-panel">
        <div className="cap-panel-head">
          <h2 id="he-day">Starting at {w.early.slice(0, 5)} keeps crews out of the worst afternoon heat</h2>
          <span>WBGT by hour on {dayLabel(hot.date)}, with both shift windows</span>
        </div>
        <div className="cap-legend">
          {BANDS.map((b) => (
            <span key={b.metric}>
              <span className="cap-swatch" style={{ background: b.color }} />
              {units === "imperial" ? b.imperial : b.metric}
            </span>
          ))}
        </div>
        <div className="heat-strip" style={{ "--hours": hot.hourly.length }}>
          <div className="heat-row">
            <span className="heat-label">Hour</span>
            <div className="heat-cells">
              {hot.hourly.map((x) => <span key={x.hour} className="heat-hour">{String(x.hour).padStart(2, "0")}</span>)}
            </div>
          </div>
          <div className="heat-row">
            <span className="heat-label">WBGT</span>
            <div className="heat-cells">
              {hot.hourly.map((x) => {
                const b = bandOf(x.c);
                const dark = b.max > 29.44;
                return (
                  <span key={x.hour} className="heat-cell" style={{ background: b.color, color: dark ? "#FFFFFF" : "var(--ink)" }}
                    title={`${String(x.hour).padStart(2, "0")}:00 ${temp(x.c, units, 1)}`}>
                    {temp(x.c, units).replace(/°[CF]/, "")}
                  </span>
                );
              })}
            </div>
          </div>
          <div className="heat-row">
            <span className="heat-label">Today&apos;s shift</span>
            <div className="heat-cells is-track">
              <Window start={w.standard_start} hours={w.standard_hours} hourly={hot.hourly} />
            </div>
            <span className="heat-note">{w.standard} · {pct(hot.loss_standard)} expected loss</span>
          </div>
          <div className="heat-row">
            <span className="heat-label">Early shift</span>
            <div className="heat-cells is-track">
              <Window start={w.early_start} hours={w.early_hours} hourly={hot.hourly} />
            </div>
            <span className="heat-note">{w.early} · {pct(hot.loss_early)} expected loss</span>
          </div>
        </div>
        <p className="cap-foot">
          Loss starts above {temp(h.threshold_c, units)} WBGT and rises with every degree across the shift. It is fitted on
          this tenant&apos;s output per crew-hour, and is higher for crews in their first days of the season.
        </p>
      </section>

      <section aria-labelledby="he-week" className="cap-panel is-flush">
        <div className="cap-panel-head is-padded">
          <h2 id="he-week">The week ahead, by ranch</h2>
          <span>Daily maximum WBGT and expected heat loss on the {w.standard.slice(0, 5)} start</span>
        </div>
        <div className="cap-scroll">
          <table className="cap-table">
            <thead>
              <tr>
                <th scope="col">Ranch</th>
                {h.outlook[0].days.map((d) => <th key={d.date} scope="col" className="num">{dayLabel(d.date)}</th>)}
              </tr>
            </thead>
            <tbody>
              {h.outlook.map((r) => (
                <tr key={r.ranch}>
                  <th scope="row">{r.ranch}</th>
                  {r.days.map((d) => (
                    <td key={d.date} className="num">
                      <strong className={d.max_c >= 30.56 ? "is-low" : ""}>{temp(d.max_c, units)}</strong>
                      <br />
                      <span className="cap-sub-cell">{d.loss == null ? "no shifts" : pct(d.loss)}</span>
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section aria-labelledby="he-acc" className="cap-panel is-flush">
        <div className="cap-panel-head is-padded">
          <h2 id="he-acc">Acclimatization this week</h2>
          <Link href="/actions?action=open-acclimatization" className="cap-link">Review the plan →</Link>
        </div>
        <div className="cap-scroll">
          <table className="cap-table">
            <thead>
              <tr>
                <th scope="col">Crew group</th>
                <th scope="col" className="num">Crews</th>
                <th scope="col">Days this season</th>
                <th scope="col">Hours plan</th>
                <th scope="col">Breaks above {temp(29.44, units)}</th>
              </tr>
            </thead>
            <tbody>
              {h.acclimatization.map((g) => (
                <tr key={g.group}>
                  <th scope="row">{g.group}</th>
                  <td className="num">{g.crews}</td>
                  <td>{g.days}</td>
                  <td>{g.plan}</td>
                  <td>{g.breaks}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="cap-foot">
          Counted on {firstDay ? dayLabel(firstDay) : "the first day of the week"}. Hours plans are set per crew. Welo never
          sets or adjusts an individual worker&apos;s piece-rate target from health or heat data.
        </p>
      </section>
    </>
  );
}
