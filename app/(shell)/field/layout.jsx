import { notFound } from "next/navigation";
import ModuleTabs from "@/components/platform/ModuleTabs";
import SyntheticBanner from "@/components/SyntheticBanner";
import fieldOperationsModule from "@/modules/field-operations/module";
import { canVisit } from "@/lib/platform/roles";
import { getSession } from "@/lib/platform/session";
import { getTenantManifest } from "@/lib/platform/tenantContext";

/*
  Field operations layout.

  Gated here, like the control centre, so no field screen opens for a tenant
  that does not carry the module, whichever way it was reached. The tabs show
  only the screens this session may open: operations sees cover and overtime,
  and the occupational health tab is not offered to it at all.
*/
export default async function FieldLayout({ children }) {
  const manifest = await getTenantManifest();
  if (!manifest.modules.fieldOperations) notFound();
  const session = await getSession();
  const screens = fieldOperationsModule.screens.filter((s) => canVisit(session, s.href));

  return (
    <div className="page">
      <SyntheticBanner synthetic={manifest.tenant.synthetic && !manifest.tenant.quietNotes} />
      <header style={{ paddingTop: 36, maxWidth: 760 }}>
        <div className="eyebrow">{fieldOperationsModule.label}</div>
        <h1 style={{ fontSize: 28, marginTop: 10, letterSpacing: "-0.03em" }}>
          Keeping the network staffed
        </h1>
        <p style={{ marginTop: 10, color: "var(--ink-mute)", fontSize: 14.5 }}>
          {manifest.tenant.descriptor}. Which depots will be short of qualified cover in the next
          two weeks, what that costs in overtime, and where care should go first. Every figure is
          cohort level, and suppressed below {manifest.suppressionThreshold}.
        </p>
      </header>

      <ModuleTabs screens={screens} />
      <div style={{ marginTop: 24 }}>{children}</div>
    </div>
  );
}
