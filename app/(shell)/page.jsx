import Link from "next/link";
import { redirect } from "next/navigation";
import { aggregates as sickLeave, meta as sickLeaveMeta } from "@/modules/sick-leave/data/sampleData";
import { num, pct } from "@/modules/sick-leave/format";
import { CurrencyNote, Money } from "@/components/platform/Currency";
import { guard } from "@/lib/platform/guard";
import { PERMISSIONS } from "@/lib/platform/roles";
import { getTenantManifest } from "@/lib/platform/tenantContext";

export const metadata = {
  title: "Overview | Welo Workforce Capacity Platform",
};

// The platform's landing screen: what this tenant runs and where the weight
// currently sits, with a route into each enabled module. Deliberately thin.
// Its job is orientation, not analysis; the modules do the analysis.
export default async function Overview() {
  await guard(PERMISSIONS.VIEW_OVERVIEW);

  const manifest = await getTenantManifest();
  const m = manifest.modules;
  // A tenant with productive capacity lands on it; this overview is for one without.
  if (m.capacity) redirect("/capacity");
  const sl = sickLeave.headline;

  return (
    <div className="page">
      <header style={{ paddingTop: 36, maxWidth: 680 }}>
        <div className="eyebrow">{manifest.tenant.name}</div>
        <h1 style={{ fontSize: 30, marginTop: 10, letterSpacing: "-0.03em" }}>Overview</h1>
        <p style={{ marginTop: 10, color: "var(--ink-mute)", fontSize: 14.5 }}>
          Modules enabled for this tenant, and where absence and entitlement currently
          concentrate. Every figure is cohort level and suppressed below{" "}
          {manifest.suppressionThreshold}.
        </p>
      </header>

      <div className="section grid grid-2">
        {m.fieldOperations ? (
          <ModuleCard
            href="/field"
            tag="Field operations"
            title="Crew and standby cover"
            body="Where crews and the standby roster will be short of qualified cover in the next two weeks, what that costs in overtime, and the health causes behind it."
            stats={[]}
          />
        ) : null}

        {m.absence ? (
          <ModuleCard
            href="/absence"
            tag="Absence analytics"
            title="Absence and fatigue"
            body="Predicted absence, fatigue and cost exposure across the covered workforce, with live what-if scoring against the trained model."
            stats={[]}
          />
        ) : null}

        {m.sickLeave ? (
          <ModuleCard
            href="/sick-leave"
            tag="Sick leave"
            title="Statutory sick leave"
            body="BCEA entitlement burn, condition mix at chapter level, cover planning and certification compliance."
            stats={[
              ["Sick leave rate", pct(sl.sickLeaveRatePct)],
              ["Sick days", num(sl.totalSickDays)],
              // A node rather than a string: this screen stays a server
              // component and the leaf does the converting.
              ["Indicative cost", <Money key="cost" zar={sl.indicativeCostRand} compact />],
              ["Covered", num(sickLeaveMeta.cohortSize)],
            ]}
          />
        ) : null}
      </div>

      {/* The one money figure on this screen is inside a card, so the caveat
          sits under the grid rather than in the card and clear of the link. */}
      {m.sickLeave ? <CurrencyNote /> : null}

      {!m.controlCentre ? (
        <div className="section">
          <div className="card cream">
            <div className="eyebrow">Next phase</div>
            <div className="card-title" style={{ marginTop: 10 }}>Control centre</div>
            <p className="card-note" style={{ marginBottom: 0 }}>
              Interventions, alert rules, playbooks and outcome tracking, so cohorts are acted
              on inside the platform rather than exported. Not enabled for this tenant: it is
              switched on per tenant once the actions store and the outbound task integration
              have passed their delta test.
            </p>
          </div>
        </div>
      ) : null}
    </div>
  );
}

function ModuleCard({ href, tag, title, body, stats }) {
  return (
    <Link
      href={href}
      className="card product-card"
      style={{ textDecoration: "none", color: "var(--ink)", display: "block" }}
    >
      <div className="eyebrow">{tag}</div>
      <div style={{ fontSize: 20, fontWeight: 600, letterSpacing: "-0.025em", marginTop: 10 }}>
        {title}
      </div>
      <p style={{ marginTop: 10, color: "var(--ink-mute)", fontSize: 13.5, lineHeight: 1.55 }}>
        {body}
      </p>
      {stats.length ? (
        <div
          style={{
            display: "grid",
            gridTemplateColumns: "repeat(2, 1fr)",
            gap: 12,
            marginTop: 16,
            paddingTop: 14,
            borderTop: "1px solid var(--line-soft)",
          }}
        >
          {stats.map(([label, value]) => (
            <div key={label}>
              <div className="caption">{label}</div>
              <div style={{ fontSize: 18, fontWeight: 600, letterSpacing: "-0.02em", marginTop: 2 }}>
                {value}
              </div>
            </div>
          ))}
        </div>
      ) : null}
      <div style={{ marginTop: 18, color: "var(--red)", fontSize: 13, fontWeight: 500 }}>
        Open module
      </div>
    </Link>
  );
}
