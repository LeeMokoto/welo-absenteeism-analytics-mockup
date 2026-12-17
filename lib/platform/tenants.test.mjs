import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync, statSync } from "node:fs";
import { join, relative, sep } from "node:path";
import { fileURLToPath } from "node:url";

import {
  BASE_TENANT,
  DEMO_TENANTS,
  SWITCH_TENANTS,
  canSwitch,
  offeredScreens,
  screenOffered,
  pinnedSector,
  resolveTenant,
  scopedStorageKey,
  tenantOptions,
  tenantsToBuild,
} from "./tenants.js";
import { CURRENCY_CODES } from "./currency.js";

/*
  The tenant switch, and the one rule it must never bend: a real client
  deployment is one tenant. Only a synthetic demo that has not pinned a
  sector offers the switch, and no browser ever receives two tenants' data.
*/

// The tenants a shared demo switches between.
const BOTH = SWITCH_TENANTS.map((t) => t.key);

/*
  The productive capacity demo: four tenants on one shell, three blue collar
  and one white collar. Everything that differs between them is a label in
  DEMO_TENANTS, so the screens stay tenant-blind.
*/
test("the switch offers the four capacity tenants, in order", () => {
  assert.deepEqual(BOTH, [BASE_TENANT, "agriculture", "transport", "service"]);
  assert.deepEqual(SWITCH_TENANTS.map((t) => t.short), ["Mining & Power", "Agriculture", "Transport", "Service operations"]);
});

test("three blue collar tenants and one white collar", () => {
  const collars = SWITCH_TENANTS.map((t) => t.collar);
  assert.equal(collars.filter((c) => c === "blue").length, 3);
  assert.deepEqual(SWITCH_TENANTS.filter((t) => t.collar === "white").map((t) => t.key), ["service"]);
});

test("every tenant says what its groups are called, and none of them is a person", () => {
  const PERSON = /\b(employee|individual|person|people|worker|staff member)s?\b/i;
  for (const t of DEMO_TENANTS) {
    assert.ok(t.groupLabel, `${t.key} has no group label`);
    assert.ok(!PERSON.test(t.groupLabel), `${t.key} reports on "${t.groupLabel}"`);
  }
  for (const t of DEMO_TENANTS) {
    assert.ok(t.groupSingular, `${t.key} has no singular group word`);
    assert.ok(!PERSON.test(t.groupSingular), `${t.key} reports on "${t.groupSingular}"`);
  }
  const labels = Object.fromEntries(SWITCH_TENANTS.map((t) => [t.key, t.groupLabel]));
  assert.deepEqual(labels, { base: "Crews", agriculture: "Crews", transport: "Route groups", service: "Teams" });
  // Drivers work in route groups out of depots: the depot is the site.
  assert.equal(SWITCH_TENANTS.find((t) => t.key === "transport").siteLabel, "Depots");
  // A grower's crews pick within field blocks: the block is the site.
  assert.equal(SWITCH_TENANTS.find((t) => t.key === "agriculture").siteLabel, "Field blocks");
});

test("each tenant gets the fatigue-type driver that fits its work", () => {
  const variants = Object.fromEntries(SWITCH_TENANTS.map((t) => [t.key, t.driverVariant]));
  assert.deepEqual(variants, { base: "fatigue", agriculture: "heat", transport: "duty-hours", service: "strain" });
  for (const t of DEMO_TENANTS) assert.ok(t.driverLabel, `${t.key} has no driver label`);
});

test("each tenant starts in its own currency and units", () => {
  for (const t of DEMO_TENANTS) {
    assert.ok(CURRENCY_CODES.includes(t.currency), `${t.key}: currency ${t.currency}`);
    assert.ok(["metric", "imperial"].includes(t.units), `${t.key}: units ${t.units}`);
  }
  const ag = DEMO_TENANTS.find((t) => t.key === "agriculture");
  assert.equal(ag.currency, "USD");
  assert.equal(ag.units, "imperial");
  assert.equal(DEMO_TENANTS.find((t) => t.key === BASE_TENANT).currency, "ZAR");
  assert.equal(DEMO_TENANTS.find((t) => t.key === "service").currency, "ZAR");
});

test("the white collar tenant says it does not monitor screens, keystrokes or calendars", () => {
  const service = DEMO_TENANTS.find((t) => t.key === "service");
  assert.match(service.privacyNote, /keystroke/i);
  assert.match(service.privacyNote, /screen/i);
  assert.match(service.privacyNote, /calendar/i);
});

test("a tenant with no clinical pathway does not carry the sick leave module", () => {
  for (const t of DEMO_TENANTS.filter((x) => x.clinicalLabel === null)) {
    assert.equal(t.modules?.sickLeave, false, `${t.key} has no clinical pathway but carries sick leave`);
  }
});

test("a tenant with only a capacity feed has the absence screens off", () => {
  const ag = DEMO_TENANTS.find((t) => t.key === "agriculture");
  assert.equal(ag.modules.absence, false);
  assert.equal(ag.modules.capacity, true);
  assert.equal(ag.driverVariant, "heat");
});

test("hospitality is parked: out of the switch, still built by its own deployment", () => {
  const h = DEMO_TENANTS.find((t) => t.key === "hospitality");
  assert.equal(h.pinnedOnly, true);
  assert.ok(!BOTH.includes("hospitality"));
  const env = { WELO_TENANT_SECTOR: "hospitality" };
  assert.deepEqual(tenantsToBuild(env), [{ key: "hospitality", sector: "hospitality" }]);
  assert.equal(resolveTenant({ env, available: ["hospitality"], fallback: "hospitality" }), "hospitality");
});

test("the pinned distributor is a Mining & Power variant and keeps its own screens", () => {
  const base = DEMO_TENANTS.find((t) => t.key === BASE_TENANT);
  const u = DEMO_TENANTS.find((t) => t.key === "utilities");
  assert.equal(u.variantOf, BASE_TENANT);
  for (const field of ["groupLabel", "driverVariant", "driverLabel", "currency", "units", "collar"]) {
    assert.equal(u[field], base[field], field);
  }
  assert.equal(u.quietNotes, true);
  assert.equal(u.modules.fieldOperations, true);
  assert.deepEqual(u.hiddenScreens, ["/absence/demand", "/absence/cost"]);
});

test("an unpinned synthetic demo offers the switch", () => {
  assert.equal(canSwitch({}), true);
  assert.equal(canSwitch({ WELO_TENANT_SYNTHETIC: "1" }), true);
});

test("a deployment pinned to a sector does not switch", () => {
  assert.equal(pinnedSector({ WELO_TENANT_SECTOR: " Hospitality " }), "hospitality");
  assert.equal(canSwitch({ WELO_TENANT_SECTOR: "hospitality" }), false);
});

test("a deployment holding real data never switches", () => {
  for (const v of ["0", "false", "off", "no"]) {
    assert.equal(canSwitch({ WELO_TENANT_SYNTHETIC: v }), false, v);
  }
});

test("a demo can turn the switch off", () => {
  assert.equal(canSwitch({ WELO_TENANT_SWITCH: "0" }), false);
});

test("the cookie chooses the tenant on a demo", () => {
  assert.equal(resolveTenant({ env: {}, cookie: "transport", available: BOTH }), "transport");
  assert.equal(resolveTenant({ env: {}, cookie: BASE_TENANT, available: BOTH }), BASE_TENANT);
});

test("with no cookie, the demo shows its default", () => {
  assert.equal(resolveTenant({ env: {}, available: BOTH }), BASE_TENANT);
});

test("a pinned deployment ignores the cookie", () => {
  const env = { WELO_TENANT_SECTOR: "hospitality" };
  assert.equal(resolveTenant({ env, cookie: BASE_TENANT, available: ["hospitality"], fallback: "hospitality" }), "hospitality");
});

test("a real-data deployment ignores the cookie", () => {
  const env = { WELO_TENANT_SYNTHETIC: "0" };
  assert.equal(resolveTenant({ env, cookie: "hospitality", available: [BASE_TENANT] }), BASE_TENANT);
});

test("a cookie naming a tenant the build does not carry falls back", () => {
  assert.equal(resolveTenant({ env: {}, cookie: "hospitality", available: [BASE_TENANT] }), BASE_TENANT);
  assert.equal(resolveTenant({ env: {}, cookie: "nosuch", available: BOTH }), BASE_TENANT);
  assert.equal(resolveTenant({ env: {}, cookie: "../../etc", available: BOTH }), BASE_TENANT);
});

test("a data build carries every demo tenant only when it can switch", () => {
  assert.deepEqual(tenantsToBuild({}).map((t) => t.key), BOTH);
  assert.deepEqual(tenantsToBuild({ WELO_TENANT_SECTOR: "hospitality" }), [{ key: "hospitality", sector: "hospitality" }]);
  assert.deepEqual(tenantsToBuild({ WELO_TENANT_SYNTHETIC: "0" }), [{ key: BASE_TENANT, sector: null }]);
});

test("the switch offers only tenants the build carries", () => {
  assert.deepEqual(tenantOptions([BASE_TENANT]).map((t) => t.key), [BASE_TENANT]);
  assert.deepEqual(tenantOptions(BOTH).map((t) => t.key), BOTH);
  for (const t of tenantOptions(BOTH)) assert.ok(t.name && t.short);
});

test("a pinned-only tenant is never offered, chosen or built by the shared demo", () => {
  const pinnedOnly = DEMO_TENANTS.filter((t) => t.pinnedOnly).map((t) => t.key);
  assert.ok(pinnedOnly.includes("utilities"));
  assert.ok(pinnedOnly.includes("hospitality"));
  const all = DEMO_TENANTS.map((t) => t.key);
  for (const key of pinnedOnly) {
    assert.ok(!tenantOptions(all).some((t) => t.key === key), `${key} offered by the switch`);
    assert.ok(!tenantsToBuild({}).some((t) => t.key === key), `${key} built by the shared demo`);
    assert.equal(resolveTenant({ env: {}, cookie: key, available: all }), BASE_TENANT, `${key} chosen by cookie`);
  }
});

test("a pinned-only tenant is built and shown by its own deployment", () => {
  const env = { WELO_TENANT_SECTOR: "utilities" };
  assert.deepEqual(tenantsToBuild(env), [{ key: "utilities", sector: "utilities" }]);
  assert.equal(resolveTenant({ env, available: ["utilities"], fallback: "utilities" }), "utilities");
  assert.equal(canSwitch(env), false);
});

test("browser storage is per tenant, and the base tenant keeps its old keys", () => {
  const key = "welo.control-centre.interventions.v1";
  assert.equal(scopedStorageKey(key, BASE_TENANT), key);
  assert.equal(scopedStorageKey(key, null), key);
  assert.notEqual(scopedStorageKey(key, "hospitality"), key);
  assert.notEqual(scopedStorageKey(key, "hospitality"), scopedStorageKey(key, BASE_TENANT));
});

test("every demo tenant has a name and a short label for the switch", () => {
  const keys = new Set();
  for (const t of DEMO_TENANTS) {
    assert.ok(t.key && t.name && t.short && t.descriptor, t.key);
    assert.ok(!keys.has(t.key), `duplicate tenant ${t.key}`);
    keys.add(t.key);
  }
});

/*
  The generated data modules hold every tenant a demo build carries. A client
  component that imported one would ship every tenant's figures to the
  browser. Only server code may import them, through tenantContext.js, which
  must itself stay out of client code.
*/
const ROOT = fileURLToPath(new URL("../..", import.meta.url));
function sourceFiles(dir, out = []) {
  for (const name of readdirSync(dir)) {
    if (name === "node_modules" || name.startsWith(".")) continue;
    const full = join(dir, name);
    if (statSync(full).isDirectory()) sourceFiles(full, out);
    else if (/\.(js|jsx|mjs)$/.test(name) && !name.endsWith(".test.mjs")) out.push(full);
  }
  return out;
}

test("no client component imports tenant data or the tenant context", () => {
  const offences = [];
  for (const dir of ["app", "components", "modules", "lib"]) {
    for (const file of sourceFiles(join(ROOT, dir))) {
      const text = readFileSync(file, "utf8");
      if (!/^\s*["']use client["']/.test(text)) continue;
      if (/data\/portfolio|data\/series|data\/feeds|tenantContext/.test(text)) {
        offences.push(relative(ROOT, file).split(sep).join("/"));
      }
    }
  }
  assert.deepEqual(offences, [], `client components importing tenant data:\n${offences.join("\n")}`);
});

test("pages and routes read tenant data through the tenant context only", () => {
  const offences = [];
  for (const file of sourceFiles(join(ROOT, "app"))) {
    const text = readFileSync(file, "utf8");
    if (/from\s+["'][^"']*(absence\/data\/portfolio|control-centre\/data\/series)["']/.test(text)) {
      offences.push(relative(ROOT, file).split(sep).join("/"));
    }
  }
  assert.deepEqual(offences, [], `direct imports of tenant data:\n${offences.join("\n")}`);
});

test("the utilities tenant hides the two absence screens its data cannot fill", async () => {
  const { default: absenceModule } = await import("../../modules/absence/module.js");
  const hrefs = absenceModule.screens.map((s) => s.href);
  const utilities = DEMO_TENANTS.find((t) => t.key === "utilities");
  assert.deepEqual([...utilities.hiddenScreens].sort(), ["/absence/cost", "/absence/demand"]);
  for (const href of utilities.hiddenScreens) assert.ok(hrefs.includes(href), `${href} is a real absence screen`);
  assert.equal(screenOffered(utilities, "/absence/demand"), false);
  assert.equal(screenOffered(utilities, "/absence"), true);
  assert.deepEqual(
    offeredScreens(utilities, absenceModule.screens).map((s) => s.href),
    hrefs.filter((h) => h !== "/absence/demand" && h !== "/absence/cost")
  );
  // Only tenants whose data has no demand pattern hide them: the distributor
  // and the transport fleet. Every other tenant keeps every screen.
  for (const t of DEMO_TENANTS.filter((t) => !["utilities", "transport"].includes(t.key))) {
    assert.equal(offeredScreens(t, absenceModule.screens).length, hrefs.length, t.key);
  }
});

/*
  A screen is hidden because the tenant's data cannot fill it, so the two must
  agree: a tenant whose built data lacks the demand or staffing cost section
  hides that screen, and one whose data has it does not. Checked against the
  generated module data, when a build has made it.
*/
const PORTFOLIO = fileURLToPath(new URL("../../modules/absence/data/portfolio.js", import.meta.url));
let builtPortfolios = null;
try {
  statSync(PORTFOLIO);
  ({ portfolios: builtPortfolios } = await import("../../modules/absence/data/portfolio.js"));
} catch {
  /* not built in this checkout */
}

test("a tenant hides an absence screen exactly when its data cannot fill it", { skip: !builtPortfolios && "module data not built" }, () => {
  const needs = { "/absence/demand": "demand", "/absence/cost": "staffing_cost" };
  for (const [key, data] of Object.entries(builtPortfolios)) {
    const t = DEMO_TENANTS.find((x) => x.key === key);
    for (const [href, section] of Object.entries(needs)) {
      assert.equal(screenOffered(t, href), Boolean(data[section]), `${key}: ${href} offered against ${section} present`);
    }
  }
});
