/*
  The shell's navigation, grouped by the productive capacity story.

  - Capacity: how much of the planned time became effective work.
  - Drivers: what took the rest (absence, fatigue or heat, presenteeism).
  - Act: what was done about it, and whether it worked.
  - Clinical: the restricted pathways. A screen flagged `clinical` sits here
    whichever module it belongs to, so the clinical screens are found in one
    place and never beside the operational ones.

  Each module declares the group its screens sit in (`navGroup`); a module
  that declares none, or names a group that does not exist, sits under
  Drivers. Each item carries its module's label, so the shell can head each
  module's screens where a group holds more than one module.

  Pure, and free of import aliases, so it can be tested without a framework.
  manifest.js supplies the tenant's enabled modules.
*/

import { offeredScreens } from "./tenants.js";

export const NAV_GROUPS = ["Capacity", "Drivers", "Act", "Clinical"];

/*
  Whether a screen fits the tenant's driver: the fatigue page for a roster
  driver, the heat page for heat. A screen with neither rule fits every tenant.
*/
export function variantFits(screen, manifest = {}) {
  const v = manifest.tenant?.driverVariant || "fatigue";
  if (screen.onlyVariant && !screen.onlyVariant.includes(v)) return false;
  if (screen.exceptVariant && screen.exceptVariant.includes(v)) return false;
  return true;
}

/* Whether a tenant has a module: its own flag, and every module it requires. */
export function moduleEnabled(mod, manifest = {}) {
  return Boolean(manifest.modules?.[mod.enabledBy]) && (mod.requires || []).every((k) => manifest.modules?.[k]);
}

const FALLBACK_GROUP = "Drivers";

export function groupNavigation(modules = [], manifest = {}) {
  const groups = new Map(NAV_GROUPS.map((g) => [g, []]));
  // A tenant with a capacity module lands on its overview; the platform's
  // generic overview is for a tenant without one.
  if (!modules.some((m) => m.navGroup === "Capacity")) {
    groups.get("Capacity").push({ href: "/", label: "Overview" });
  }

  for (const mod of modules) {
    const home = NAV_GROUPS.includes(mod.navGroup) ? mod.navGroup : FALLBACK_GROUP;
    for (const screen of offeredScreens(manifest, mod.screens).filter((x) => variantFits(x, manifest))) {
      const { labelFrom, onlyVariant, exceptVariant, ...rest } = screen;
      // A screen labelled from the tenant: "Crews" for one, "Teams" for another.
      const label = (labelFrom && manifest.tenant?.[labelFrom]) || screen.label;
      groups.get(screen.clinical ? "Clinical" : home).push({ ...rest, label, module: mod.label });
    }
  }

  const nav = [...groups]
    .filter(([, items]) => items.length > 0)
    .map(([section, items]) => ({ section, items }));
  nav.push({ section: "Administration", items: [{ href: "/admin", label: "Tenant and modules" }] });
  return nav;
}
