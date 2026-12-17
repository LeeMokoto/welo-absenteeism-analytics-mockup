import { groupInt, pct } from "@/modules/capacity/format";

/*
  The presenteeism pulse: how much capacity is lost to people working while
  unwell, from a short anonymous survey. Results only for crews with 5 or more
  answers. The pulse has one free-text question, and its answers are never
  shown here: they are summarised, and never for a group under 10.
*/

const QUESTIONS = [
  "Over the last four weeks, how well did you work compared with your usual best? (0 to 10)",
  "On how many working days did a health problem slow you down?",
  "What was the main cause? (stress, sleep, pain, illness, other, prefer not to say)",
  "Did you come to work while feeling unwell? (never, once or twice, more often)",
  "What one change would help most? (free text)",
];

const PROTECTIONS = [
  "Anonymous link, with no login and no employee number.",
  "Results only for groups of 5 or more people.",
  "Free-text answers are summarised, and never shown for groups under 10.",
  "Managers see their group's result, never anyone's answers.",
  "Data is stored in South Africa and deleted after 24 months.",
];

export default function PulseDriver({ feed, tenant }) {
  const p = feed.drivers.pulse;
  const first = p.trend[0];
  const max = Math.max(...p.trend.map((t) => t.share || 0), 0.001);
  const change = (p.share - first.share) * 100;
  const title =
    Math.abs(change) < 0.15
      ? `Steady since ${first.month}`
      : change > 0
        ? `Rising since ${first.month}`
        : `Falling since ${first.month}`;
  const group = tenant.groupLabel.toLowerCase();
  const missing = p.crews_reportable - p.crews_reported;
  // Small groups (a few drivers each) are reported by site, where answers reach 5.
  const bySite = p.level === "site";

  return (
    <>
      <div className="cap-head">
        <div>
          <h1 className="cap-title">Presenteeism pulse</h1>
          <p className="cap-sub">
            {p.month} pulse · {groupInt(p.answered)} of {groupInt(p.people)} people answered ·
            {bySite ? `results by ${tenant.siteSingular}, from 5 or more answers` : `results for ${group} of 5 or more`}
          </p>
        </div>
      </div>

      <section aria-label="Pulse summary" className="cap-tiles">
        <div className="cap-tile">
          <div className="cap-tile-label">Capacity lost at work</div>
          <div className="cap-tile-value">{pct(p.share)}</div>
          <div className="cap-tile-foot">{first.month}: {pct(first.share)}</div>
        </div>
        <div className="cap-tile">
          <div className="cap-tile-label">Response rate</div>
          <div className="cap-tile-value">{pct(p.response_rate, 0)}</div>
          <div className="cap-tile-foot">anonymous link, no login</div>
        </div>
        <div className="cap-tile">
          <div className="cap-tile-label">{bySite ? tenant.siteLabel : tenant.groupLabel} reported</div>
          <div className="cap-tile-value">
            {bySite ? `${p.sites_reported} of ${p.sites}` : `${p.crews_reported} of ${p.crews_reportable}`}
          </div>
          <div className="cap-tile-foot">
            {bySite ? `${group} are too small to report on their own` : `${missing} had fewer than 5 answers`}
          </div>
        </div>
        <div className="cap-tile">
          <div className="cap-tile-label">Worked while unwell</div>
          <div className="cap-tile-value">{pct(p.worked_unwell, 0)}</div>
          <div className="cap-tile-foot">at least twice in 4 weeks</div>
        </div>
      </section>

      <div className="cap-two">
        <section aria-labelledby="pu-trend" className="cap-panel">
          <div className="cap-panel-head">
            <h2 id="pu-trend">{title}</h2>
            <span>Capacity lost at work, by pulse</span>
          </div>
          <div className="cap-bars" role="img"
            aria-label={p.trend.map((t) => `${t.month} ${pct(t.share)}`).join(", ")}>
            {p.trend.map((t, i) => (
              <div key={t.month} className="cap-bar">
                <span className="cap-bar-value">{pct(t.share)}</span>
                <span className={"cap-bar-fill" + (i === p.trend.length - 1 ? " is-hot" : "")}
                  style={{ height: `${Math.round(((t.share || 0) / max) * 100)}%` }} />
                <span className="cap-bar-label">{t.month}</span>
              </div>
            ))}
          </div>
        </section>

        <section aria-labelledby="pu-qs" className="cap-panel">
          <h2 id="pu-qs" className="cap-h2" style={{ margin: 0 }}>The five questions</h2>
          <ol className="cap-list">
            {QUESTIONS.map((q) => <li key={q}>{q}</li>)}
          </ol>
          <p className="cap-foot">
            Takes about two minutes, in {feed.notes?.presenteeism?.languages || "English"}.
          </p>
        </section>
      </div>

      <section aria-labelledby="pu-cause" className="cap-panel is-flush">
        <div className="cap-panel-head is-padded">
          <h2 id="pu-cause">By {tenant.siteSingular} and cause</h2>
          <span>Share of planned time lost at work, {p.month}</span>
        </div>
        <div className="cap-scroll">
          <table className="cap-table">
            <thead>
              <tr>
                <th scope="col">{tenant.siteSingular[0].toUpperCase() + tenant.siteSingular.slice(1)}</th>
                {p.causes.map((c) => <th key={c} scope="col" className="num">{c}</th>)}
                <th scope="col" className="num">Total</th>
              </tr>
            </thead>
            <tbody>
              {p.by_site.map((r) => (
                <tr key={r.site}>
                  <th scope="row">{r.site}</th>
                  {p.causes.map((c) => <td key={c} className="num">{pct(r.causes[c], 2)}</td>)}
                  <td className="num strong">{pct(r.total)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section aria-labelledby="pu-privacy" className="cap-panel">
        <h2 id="pu-privacy" className="cap-h2" style={{ margin: 0 }}>How answers are protected</h2>
        <ul className="cap-list">
          {PROTECTIONS.map((x) => <li key={x}>{x}</li>)}
        </ul>
      </section>
    </>
  );
}
