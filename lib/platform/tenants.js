/*
  Which tenant a request is for.

  A real client deployment is one tenant, and nothing here changes that: when
  the deployment names its sector (WELO_TENANT_SECTOR), or holds real data
  (WELO_TENANT_SYNTHETIC=0), the tenant is fixed and no switch is offered.

  A synthetic demo is different. It exists to show the product, and showing
  the same product for a mining and power group, a grower, a transport fleet
  and a service centre, one after the other in the same meeting, is the
  point. So an unpinned synthetic demo
  carries every demo tenant's data and lets the visitor choose, by a cookie,
  much as the currency toggle lets them choose Rand or dollars. Every page and
  API route resolves the tenant from that cookie on the server; nothing on the
  client ever holds two tenants' figures at once.

  These rules are pure so they can be tested without a request. The server
  side that reads the cookie is tenantContext.js.
*/

export const TENANT_COOKIE = "welo_demo_tenant";

// The base workforce, the tenant a demo shows when nothing is chosen.
export const BASE_TENANT = "base";

/*
  The demo tenants, in the order the switch offers them. `sector` names the
  cohort the data scripts read (null for the base workforce); `modules` holds
  module defaults that differ by tenant. A deployment's own WELO_MODULE_*
  variables still win over these.

  The demo measures productive capacity: the share of planned crew hours that
  became effective work, net of absence, fatigue or heat, and presenteeism.
  Four tenants show it, three blue collar and one white collar. Each names the
  groups it reports on, the fatigue-type driver that fits its work, and the
  clinical pathway its health losses lead to, so the screens stay tenant-blind
  and read these labels from the manifest:

  - groupLabel: what a reporting group is called (crews, depots and
    routes, teams), and groupSingular for one of them. Groups only: no screen
    reports on a person. siteLabel and siteSingular name the places groups
    work: sites, or a grower's field blocks.
  - driverVariant: which fatigue-type driver page the tenant gets. One route
    serves all four, with different inputs.
  - currency: the display currency a visitor starts in. Figures are still
    stored in Rand; see lib/platform/currency.js.
  - units: "metric" or "imperial", for temperatures and distances.
  - clinicalLabel: the restricted clinical pathway, or null for none.
  - privacyNote: a line the shell shows under the navigation, for a promise
    specific to this kind of work.
*/

// Shared by the base tenant and the pinned distributor built on it.
const MINING_AND_POWER = {
  currency: "ZAR",
  units: "metric",
  collar: "blue",
  groupLabel: "Crews",
  groupSingular: "crew",
  driverVariant: "fatigue",
  driverLabel: "Fatigue and rosters",
  clinicalLabel: "Occupational health",
  privacyNote: null,
};

export const DEMO_TENANTS = [
  {
    key: BASE_TENANT,
    sector: null,
    name: "Demo Mining & Power Group",
    short: "Mining & Power",
    descriptor: "Shift crews across mines, processing plants and power stations",
    ...MINING_AND_POWER,
    // Productive capacity is on for a tenant once its capacity feed exists.
    modules: { capacity: true },
  },
  {
    key: "agriculture",
    sector: "agriculture",
    name: "Demo Valley Growers",
    short: "Agriculture",
    descriptor: "Picking and packhouse crews across three ranches in a US growing valley",
    currency: "USD",
    units: "imperial",
    collar: "blue",
    // Crews pick within field blocks: the block is the site, the crew the group.
    groupLabel: "Crews",
    groupSingular: "crew",
    siteLabel: "Field blocks",
    siteSingular: "field block",
    driverVariant: "heat",
    driverLabel: "Heat and acclimatization",
    // No clinical pathway: a grower's crews are not under an occupational
    // health service the platform links to.
    clinicalLabel: null,
    privacyNote: null,
    // No absence model feed yet, so the absence screens (and the control
    // centre's cohort screens, which read it) are off; productive capacity
    // and its own actions carry the tenant.
    modules: { absence: false, sickLeave: false, capacity: true },
  },
  {
    key: "transport",
    // The logistics cohort, renamed for the switch.
    sector: "logistics",
    name: "Demo Freight Lines",
    short: "Transport",
    descriptor: "Drivers on long-haul, regional and city routes from five depots in South Africa and the US",
    currency: "USD",
    units: "metric",
    collar: "blue",
    // Drivers work in route groups out of depots: the depot is the site.
    groupLabel: "Route groups",
    groupSingular: "route group",
    siteLabel: "Depots",
    siteSingular: "depot",
    driverVariant: "duty-hours",
    driverLabel: "Fatigue and hours of service",
    clinicalLabel: "Fitness to drive",
    privacyNote: null,
    /*
      Capacity screens only. The absence model's logistics feed describes a
      different workforce from these route groups (other groups, other
      headcounts), so its absence, sick leave and control centre screens are
      off here, as they are for the grower and the service centre, until an
      absence feed is built from the same route groups. Absence still has
      its capacity page (/drivers/absence), from the capacity feed.
    */
    modules: { absence: false, sickLeave: false, capacity: true },
    // The logistics feed carries no demand pattern or staffing cost by
    // department, so these two screens would only show their empty state.
    // Both fold into the capacity forecast and overview when those land.
    hiddenScreens: ["/absence/demand", "/absence/cost"],
  },
  {
    key: "service",
    sector: "service",
    name: "Demo Shared Services",
    short: "Service operations",
    descriptor: "Contact centre and back office teams on day, evening and night shifts",
    currency: "ZAR",
    units: "metric",
    collar: "white",
    // Teams work within functions: the function is the site, the team the group.
    groupLabel: "Teams",
    groupSingular: "team",
    siteLabel: "Functions",
    siteSingular: "function",
    driverVariant: "strain",
    driverLabel: "Workload strain",
    clinicalLabel: "Wellbeing referrals",
    // Office work is where monitoring tools are on offer. This product uses
    // none of them, and says so where every screen can see it.
    privacyNote: "No keystroke, screen or calendar monitoring.",
    // No absence model feed for office teams yet, so the absence screens (and
    // the control centre's cohort screens, which read it) are off, as for the
    // grower; productive capacity and its own actions carry the tenant. The
    // wellbeing referral pathway has no screen of its own yet either.
    modules: { absence: false, sickLeave: false, capacity: true },
  },
  {
    key: "hospitality",
    sector: "hospitality",
    name: "Demo Hospitality Group",
    short: "Hospitality",
    descriptor: "Hotels, restaurants and contract catering",
    /*
      Parked, not deleted. The productive capacity demo shows four tenants and
      hospitality is not one of them, so the shared demo's switch no longer
      offers it. Its data and screens stay, and a deployment pinned to the
      sector (WELO_TENANT_SECTOR=hospitality) still shows it.
    */
    pinnedOnly: true,
    currency: "ZAR",
    units: "metric",
    collar: "blue",
    groupLabel: "Departments",
    groupSingular: "department",
    driverVariant: "fatigue",
    driverLabel: "Fatigue and rosters",
    clinicalLabel: null,
    privacyNote: null,
    // Sick leave is the occupational health module built for heavy industry;
    // a hospitality tenant does not carry it.
    modules: { sickLeave: false },
  },
  {
    key: "utilities",
    sector: "utilities",
    name: "Demo Power Distributor",
    short: "Utilities",
    descriptor: "Field crews and substations across six regions, on day work and an after-hours standby roster",
    /*
      Pinned only. This tenant exists for one prospect's meeting, on its own
      deployment (WELO_TENANT_SECTOR=utilities), where WELO_TENANT_NAME puts the
      prospect's name on the shell. The shared demo never offers it, so a
      visitor to the shared demo cannot switch into a tenant built for someone
      else, and the prospect's name lives in a deployment setting, never in
      this repository.
    */
    pinnedOnly: true,
    // A variant of Mining & Power: the same labels and drivers, so it gains
    // the capacity screens as they land without losing its own.
    variantOf: BASE_TENANT,
    ...MINING_AND_POWER,
    // Field operations replaces sick leave here: its occupational health
    // screen is built for field and substation work.
    modules: { sickLeave: false, fieldOperations: true },
    /*
      Absence screens this tenant does not offer. Demand and cover reads a
      trading or scheduling pattern by department, and cost of short staffing
      reads departments that earn revenue by service. A distributor's field
      crews have neither, so both screens would only show their empty state.
      Field operations covers the same ground in its own terms: cover against
      the roster, and what the gaps cost in overtime.
    */
    hiddenScreens: ["/absence/demand", "/absence/cost"],
    /*
      Presented without the demo's disclosure notes: the synthetic data tag
      in the header, the sample data strip and the notes under each screen
      that say a figure is modelled, indicative or held in this browser.
      Everyone in this meeting knows the data is a sample, and asked for
      the screens without them. Data handling is unchanged: the tenant is
      still synthetic, and suppression below the threshold still applies.
    */
    quietNotes: true,
  },
];

/*
  Whether a tenant offers a screen, given its manifest (or the tenant itself:
  both carry hiddenScreens). A hidden screen is left out of the navigation and
  the module tabs, and its page returns a 404.
*/
export function screenOffered(manifestOrTenant, href) {
  return !(manifestOrTenant?.hiddenScreens || []).includes(href);
}

/* A module's screens, less the ones this tenant does not offer. */
export function offeredScreens(manifestOrTenant, screens = []) {
  return screens.filter((s) => screenOffered(manifestOrTenant, s.href));
}

/* The tenants a shared demo's switch can offer: everything not pinned only. */
export const SWITCH_TENANTS = DEMO_TENANTS.filter((t) => !t.pinnedOnly);

export function tenantByKey(key) {
  return DEMO_TENANTS.find((t) => t.key === key) || null;
}

export function tenantBySector(sector) {
  if (!sector) return tenantByKey(BASE_TENANT);
  return DEMO_TENANTS.find((t) => t.sector === sector) || null;
}

const off = (v) => ["0", "false", "off", "no"].includes(String(v ?? "").trim().toLowerCase());

/* The sector a deployment pins itself to, or null. */
export function pinnedSector(env = {}) {
  const s = String(env.WELO_TENANT_SECTOR || "").trim().toLowerCase();
  return s || null;
}

/*
  Whether this deployment offers the switch. Only a synthetic demo that has
  not pinned a sector, and has not turned the switch off (WELO_TENANT_SWITCH=0).
*/
export function canSwitch(env = {}) {
  if (pinnedSector(env)) return false;
  if (off(env.WELO_TENANT_SYNTHETIC ?? "1")) return false;
  if (off(env.WELO_TENANT_SWITCH ?? "1")) return false;
  return true;
}

/*
  The tenant key for a request.

  - Pinned: the pinned sector's key, whatever the cookie says.
  - Switchable: the cookie, if it names a tenant this build carries data for.
  - Otherwise: the build's default.

  `available` is the tenant keys the build carries data for; a cookie naming
  one it does not carry falls back rather than showing an empty tenant.
*/
export function resolveTenant({ env = {}, cookie, available = [BASE_TENANT], fallback = BASE_TENANT } = {}) {
  const pinned = pinnedSector(env);
  if (pinned) return tenantBySector(pinned)?.key || pinned;
  if (canSwitch(env) && cookie && available.includes(cookie) && SWITCH_TENANTS.some((t) => t.key === cookie)) return cookie;
  return available.includes(fallback) ? fallback : available[0];
}

/* The choices the switch shows: switchable demo tenants this build has data for. */
export function tenantOptions(available = []) {
  return SWITCH_TENANTS.filter((t) => available.includes(t.key)).map(({ key, name, short }) => ({ key, name, short }));
}

/*
  Which tenants a data build carries. Pinned: that sector alone. Otherwise the
  base workforce plus every switchable demo sector, so the switch has something
  to show. A pinned-only tenant is built only by its own deployment.
*/
export function tenantsToBuild(env = {}) {
  const pinned = pinnedSector(env);
  if (pinned) return [{ key: tenantBySector(pinned)?.key || pinned, sector: pinned }];
  if (!canSwitch(env)) return [{ key: BASE_TENANT, sector: null }];
  return SWITCH_TENANTS.map(({ key, sector }) => ({ key, sector }));
}

/*
  A browser storage key for the current tenant. The base tenant keeps the key
  it always had, so nothing already saved in a browser is lost; every other
  tenant gets its own, so an intervention drafted for one group never appears
  in another's list.
*/
export function scopedStorageKey(key, tenant) {
  return !tenant || tenant === BASE_TENANT ? key : `${key}.${tenant}`;
}
