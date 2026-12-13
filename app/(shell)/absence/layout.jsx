import { notFound } from "next/navigation";
import ModuleTabs from "@/components/platform/ModuleTabs";
import absenceModule from "@/modules/absence/module";
import { getTenantManifest } from "@/lib/platform/tenantContext";
import { offeredScreens } from "@/lib/platform/manifest";

// Module layout: the header and screen tabs shared by every absence screen,
// taken from the module definition so the tabs and the sidebar cannot disagree.
export default async function AbsenceLayout({ children }) {
  // Gated here, like the control centre, for a tenant without the module.
  const manifest = await getTenantManifest();
  if (!manifest.modules.absence) notFound();

  return (
    <div className="page">
      <header style={{ paddingTop: 36, maxWidth: 720 }}>
        <div className="eyebrow">{absenceModule.label}</div>
        <h1 style={{ fontSize: 28, marginTop: 10, letterSpacing: "-0.03em" }}>
          Absence and fatigue
        </h1>
        <p style={{ marginTop: 10, color: "var(--ink-mute)", fontSize: 14.5 }}>
          {absenceModule.summary}
        </p>
      </header>

      <ModuleTabs screens={offeredScreens(manifest, absenceModule.screens)} />
      <div style={{ marginTop: 24 }}>{children}</div>
    </div>
  );
}
