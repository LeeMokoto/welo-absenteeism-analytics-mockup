import { test } from "node:test";
import assert from "node:assert/strict";

import { NAV_GROUPS, groupNavigation, moduleEnabled } from "./navigation.js";
import { DEMO_TENANTS } from "./tenants.js";
import absence from "../../modules/absence/module.js";
import sickLeave from "../../modules/sick-leave/module.js";
import controlCentre from "../../modules/control-centre/module.js";
import fieldOperations from "../../modules/field-operations/module.js";
import capacity from "../../modules/capacity/module.js";
import capacityDrivers from "../../modules/capacity-drivers/module.js";
import capacityActions from "../../modules/capacity-actions/module.js";

/*
  The navigation follows the productive capacity story: Capacity, Drivers,
  Act, Clinical. The rule that matters most is the last one: a clinical screen
  sits under Clinical whatever module it comes from, so a restricted screen is
  never listed beside the operational ones.
*/

const ALL = [capacity, capacityDrivers, fieldOperations, absence, sickLeave, capacityActions, controlCentre];
const sections = (nav) => nav.map((g) => g.section);
const hrefs = (nav, section) => (nav.find((g) => g.section === section)?.items || []).map((i) => i.href);
const base = DEMO_TENANTS.find((t) => t.key === "base");
const utilities = DEMO_TENANTS.find((t) => t.key === "utilities");

test("the groups come in story order, with administration last", () => {
  assert.deepEqual(NAV_GROUPS, ["Capacity", "Drivers", "Act", "Clinical"]);
  const nav = groupNavigation([absence, sickLeave, controlCentre], base);
  assert.deepEqual(sections(nav), ["Capacity", "Drivers", "Act", "Clinical", "Administration"]);
  assert.deepEqual(hrefs(nav, "Capacity"), ["/"]);
});

test("every module declares a group that exists", () => {
  for (const mod of ALL) {
    assert.ok(NAV_GROUPS.includes(mod.navGroup), `${mod.id}: navGroup ${mod.navGroup}`);
  }
});

test("clinical screens sit under Clinical, and nowhere else", () => {
  const nav = groupNavigation(ALL, {});
  const clinical = ALL.flatMap((m) => m.screens.filter((s) => s.clinical).map((s) => s.href));
  assert.ok(clinical.length >= 2, "expected the case view and field health to be flagged clinical");
  assert.deepEqual(hrefs(nav, "Clinical").sort(), clinical.sort());
  for (const g of nav.filter((x) => x.section !== "Clinical")) {
    for (const item of g.items) assert.ok(!item.clinical, `${item.href} listed under ${g.section}`);
  }
});

test("the control centre is where a tenant acts", () => {
  const nav = groupNavigation([absence, controlCentre], base);
  assert.deepEqual(hrefs(nav, "Act"), controlCentre.screens.map((s) => s.href));
});

test("a group with nothing in it is left out", () => {
  const nav = groupNavigation([absence], base);
  assert.deepEqual(sections(nav), ["Capacity", "Drivers", "Administration"]);
});

test("a tenant's hidden screens stay hidden", () => {
  const nav = groupNavigation([absence, fieldOperations, controlCentre], utilities);
  const all = nav.flatMap((g) => g.items.map((i) => i.href));
  for (const hidden of utilities.hiddenScreens) assert.ok(!all.includes(hidden), `${hidden} offered`);
});

test("each item carries its module, so a shared group can head each module", () => {
  const nav = groupNavigation([fieldOperations, absence], utilities);
  const drivers = nav.find((g) => g.section === "Drivers").items;
  assert.deepEqual([...new Set(drivers.map((i) => i.module))], [fieldOperations.label, absence.label]);
});

test("a module with no group, or an unknown one, falls back to Drivers", () => {
  const stray = { label: "Stray", screens: [{ href: "/stray", label: "Stray" }] };
  const odd = { label: "Odd", navGroup: "Elsewhere", screens: [{ href: "/odd", label: "Odd" }] };
  const nav = groupNavigation([stray, odd], {});
  assert.deepEqual(hrefs(nav, "Drivers"), ["/stray", "/odd"]);
});

test("a tenant with productive capacity lands on it, not on the generic overview", () => {
  const nav = groupNavigation([capacity, absence], { ...base, tenant: base });
  assert.deepEqual(hrefs(nav, "Capacity"), ["/capacity", "/capacity/groups", "/capacity/forecast"]);
  const without = groupNavigation([absence], { ...base, tenant: base });
  assert.deepEqual(hrefs(without, "Capacity"), ["/"]);
});

test("the groups screen takes the tenant's word for its groups", () => {
  for (const t of DEMO_TENANTS) {
    const nav = groupNavigation([capacity], { tenant: t });
    const item = nav.find((g) => g.section === "Capacity").items.find((i) => i.href === "/capacity/groups");
    assert.equal(item.label, t.groupLabel, t.key);
    assert.ok(!("labelFrom" in item), "the label rule stays out of the rendered item");
  }
});

test("capacity actions need the control centre as well as productive capacity", () => {
  assert.equal(moduleEnabled(capacityActions, { modules: { capacity: true, controlCentre: true } }), true);
  // A real tenant has the control centre off until its store has passed review.
  assert.equal(moduleEnabled(capacityActions, { modules: { capacity: true, controlCentre: false } }), false);
  assert.equal(moduleEnabled(capacityActions, { modules: { capacity: false, controlCentre: true } }), false);
  assert.equal(moduleEnabled(capacityDrivers, { modules: { capacity: true } }), true);
});

test("drivers sit under Drivers and actions under Act, beside the modules already there", () => {
  const nav = groupNavigation([capacity, capacityDrivers, absence, capacityActions, controlCentre], { tenant: base });
  assert.deepEqual(hrefs(nav, "Drivers").slice(0, 3), ["/drivers/absence", "/drivers/fatigue", "/drivers/pulse"]);
  assert.deepEqual(hrefs(nav, "Act").slice(0, 2), ["/actions", "/actions/recovered"]);
});

test("a roster tenant gets the fatigue page under its own name; a heat tenant gets the heat page", () => {
  for (const t of DEMO_TENANTS) {
    const nav = groupNavigation([capacityDrivers], { tenant: t });
    const items = nav.find((g) => g.section === "Drivers").items;
    const fatigue = items.find((i) => i.href === "/drivers/fatigue");
    const heat = items.find((i) => i.href === "/drivers/heat");
    if (t.driverVariant === "heat") {
      assert.ok(heat && !fatigue, t.key);
    } else {
      assert.equal(fatigue.label, t.driverLabel, t.key);
      assert.ok(!heat, t.key);
    }
    for (const i of items) assert.ok(!("onlyVariant" in i) && !("exceptVariant" in i), "variant rules stay out of items");
  }
});

test("the cohort control centre needs the absence data it reads", () => {
  assert.deepEqual(controlCentre.requires, ["absence"]);
  assert.equal(moduleEnabled(controlCentre, { modules: { controlCentre: true, absence: false } }), false);
  assert.equal(moduleEnabled(controlCentre, { modules: { controlCentre: true, absence: true } }), true);
});
