import Link from "next/link";
import { num } from "@/modules/sick-leave/format";

/*
  Occupational health: what is driving the absence, and where care should go.

  Sick leave by ICD-10 chapter at region level, and one region split by depot
  to show the suppression rule holding however finely the data is cut. Injury
  on duty sits in its own column and is never added to sick leave. Every
  leading cause ends in a care pathway offered to the region, never a name.

  A server component, behind the conditions permission.
*/

function Cell({ c, threshold }) {
  if (c.suppressed) {
    const complementary = c.suppression === "complementary";
    return (
      <td
        title={
          complementary
            ? "Withheld so a suppressed cell in this row cannot be worked out from the total"
            : `Fewer than ${threshold} episodes: no figures shown`
        }
        style={{ color: "var(--ink-faint)" }}
      >
        {complementary ? "withheld" : `n<${threshold}`}
      </td>
    );
  }
  return <td>{num(c.episodes)}</td>;
}

export default function HealthScreen({ regions, depots, regionKey, regionOptions, exposures, threshold }) {
  const chapters = regions[0]?.chapters || [];
  const selected = regionOptions.find((r) => r.key === regionKey);
  const totalEpisodes = regions.reduce((a, r) => a + r.totalEpisodes, 0);
  const totalDays = regions.reduce((a, r) => a + r.totalDays, 0);
  const iodDays = regions.reduce((a, r) => a + (r.iod.suppressed ? 0 : r.iod.days), 0);
  // The cause that costs most days across all regions, from the visible cells.
  const byChapter = chapters.map((ch) => ({
    ...ch,
    days: regions.reduce((a, r) => {
      const c = r.chapters.find((x) => x.key === ch.key);
      return a + (c && !c.suppressed ? c.days : 0);
    }, 0),
  }));
  const top = [...byChapter].sort((a, b) => b.days - a.days)[0];

  return (
    <div>
      <div className="grid grid-4">
        <Tile label="Sick leave episodes, 12 months" value={num(totalEpisodes)} unit="All regions" />
        <Tile label="Sick leave days" value={num(totalDays)} unit="Injury on duty excluded" />
        <Tile label="Leading cause by days" value={top?.label || "n/a"} unit={top ? `ICD-10 ${top.codes}` : ""} />
        <Tile label="Injury on duty days" value={num(iodDays)} unit="Recorded under COIDA, kept apart" />
      </div>

      <div className="card section">
        <div className="card-title">Sick leave episodes by ICD-10 chapter and region</div>
        <p className="card-note">
          Last twelve months, chapter level only. A cell under {threshold} episodes carries no
          figures; where one cell in a row is suppressed, a second is withheld so it cannot be
          worked out from the total.
        </p>
        <div style={{ overflowX: "auto" }}>
          <table className="data">
            <thead>
              <tr>
                <th style={{ cursor: "default" }}>Region</th>
                {chapters.map((c) => (
                  <th key={c.key} style={{ cursor: "default" }} title={`ICD-10 ${c.codes}`}>{c.label}</th>
                ))}
                <th style={{ cursor: "default" }}>Injury on duty</th>
              </tr>
            </thead>
            <tbody>
              {regions.map((r) => (
                <tr key={r.key}>
                  <td>{r.name}</td>
                  {r.chapters.map((c) => (
                    <Cell key={c.key} c={c} threshold={threshold} />
                  ))}
                  <td style={{ borderLeft: "1px solid var(--line)" }}>
                    {r.iod.suppressed ? `n<${threshold}` : `${num(r.iod.cases)} cases`}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      <div className="section grid grid-2">
        <div className="card">
          <div className="card-title">Where care should go first</div>
          <p className="card-note">The two causes costing each region most days, and the pathway each points to.</p>
          <div style={{ display: "grid", gap: 14 }}>
            {regions.map((r) => (
              <div key={r.key}>
                <div style={{ fontWeight: 600, fontSize: 14 }}>{r.name}</div>
                <ul style={{ margin: "4px 0 0", paddingLeft: 18, fontSize: 13.5, color: "var(--ink-soft)" }}>
                  {r.leading.map((l) => (
                    <li key={l.key} style={{ marginTop: 4 }}>
                      <strong style={{ fontWeight: 600 }}>{l.label}</strong> ({l.codes}). {l.pathway}
                    </li>
                  ))}
                </ul>
              </div>
            ))}
          </div>
        </div>

        <div className="card">
          <div className="card-title">Exposure context</div>
          <p className="card-note">
            What field and substation work exposes people to. The standard profile, the same for
            every region until each region&apos;s occupational health team confirms its own.
          </p>
          <ul style={{ margin: 0, paddingLeft: 18, fontSize: 13.5, color: "var(--ink-soft)", display: "grid", gap: 6 }}>
            {exposures.map((e) => (
              <li key={e}>{e}</li>
            ))}
          </ul>
        </div>
      </div>

      <div className="card section">
        <div style={{ display: "flex", justifyContent: "space-between", gap: 16, flexWrap: "wrap", alignItems: "baseline" }}>
          <div className="card-title" style={{ marginBottom: 0 }}>{selected?.name} by depot</div>
          <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
            {regionOptions.map((r) => (
              <Link
                key={r.key}
                href={`/field/health?region=${r.key}`}
                className="chip"
                aria-current={r.key === regionKey ? "true" : undefined}
                style={r.key === regionKey ? { borderColor: "var(--red)", background: "var(--red-faint)", color: "var(--ink)" } : undefined}
              >
                {r.name}
              </Link>
            ))}
          </div>
        </div>
        <p className="card-note" style={{ marginTop: 10 }}>
          A depot is a small group, so much of this table is withheld. That is the rule working:
          the finer the cut, the less it shows.
        </p>
        <div style={{ overflowX: "auto" }}>
          <table className="data">
            <thead>
              <tr>
                <th style={{ cursor: "default" }}>Depot</th>
                {chapters.map((c) => (
                  <th key={c.key} style={{ cursor: "default" }} title={`ICD-10 ${c.codes}`}>{c.label}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {depots.map((d) => (
                <tr key={d.depot}>
                  <td>{d.depot}</td>
                  {d.chapters.map((c) => (
                    <Cell key={c.key} c={c} threshold={threshold} />
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      <div className="indicative long" style={{ marginTop: 18 }}>
        Modelled from directional assumptions on synthetic data. Chapter level only, cohort level
        only: no person is named, flagged or scored, and nothing here judges whether an absence is
        genuine. Injury on duty is counted apart and never added to sick leave.
      </div>
    </div>
  );
}

function Tile({ label, value, unit }) {
  return (
    <div className="metric">
      <div className="metric-label">{label}</div>
      <div className="metric-value" style={typeof value === "string" && value.length > 12 ? { fontSize: 20 } : undefined}>{value}</div>
      {unit ? <div className="metric-unit">{unit}</div> : null}
    </div>
  );
}
