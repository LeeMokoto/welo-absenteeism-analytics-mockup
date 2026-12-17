import { test } from "node:test";
import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

import { check } from "../../scripts/build-capacity-module-data.mjs";
import { BANDS, band, dayLabel, dayMonth, hours, lossLabel, lossesFor, pct, points } from "./format.js";
import capacityModule from "./module.js";

/*
  The capacity module: the build's check on the feed it carries, the
  formatting the screens rely on, and the module contract.
*/

const FEED = fileURLToPath(new URL("../../model/data/outputs/capacity_feed.base.json", import.meta.url));
const feed = existsSync(FEED) ? JSON.parse(readFileSync(FEED, "utf8")) : null;
const skip = !feed && "capacity feed not built";

test("the shipped feed passes the build's check", { skip }, () => {
  assert.deepEqual(check("base", feed), []);
});

const AG = fileURLToPath(new URL("../../model/data/outputs/capacity_feed.agriculture.json", import.meta.url));
const agFeed = existsSync(AG) ? JSON.parse(readFileSync(AG, "utf8")) : null;

test("the Agriculture feed passes the build's check and measures heat, not fatigue", { skip: !agFeed && "agriculture feed not built" }, () => {
  assert.deepEqual(check("agriculture", agFeed), []);
  assert.ok(lossesFor(agFeed).includes("heat"));
  assert.ok(!lossesFor(agFeed).includes("fatigue"));
});

const TR = fileURLToPath(new URL("../../model/data/outputs/capacity_feed.transport.json", import.meta.url));
const trFeed = existsSync(TR) ? JSON.parse(readFileSync(TR, "utf8")) : null;

test("the Transport feed passes the build's check and carries hours of service", { skip: !trFeed && "transport feed not built" }, () => {
  assert.deepEqual(check("transport", trFeed), []);
  assert.equal(trFeed.drivers.fatigue.variant, "duty-hours");
  assert.equal(trFeed.output_label, "On time vs plan");
});

const SV = fileURLToPath(new URL("../../model/data/outputs/capacity_feed.service.json", import.meta.url));
const svFeed = existsSync(SV) ? JSON.parse(readFileSync(SV, "utf8")) : null;

test("the Service feed passes the build's check and carries workload strain", { skip: !svFeed && "service feed not built" }, () => {
  assert.deepEqual(check("service", svFeed), []);
  assert.equal(svFeed.drivers.fatigue.variant, "strain");
  assert.equal(svFeed.output_label, "Cases vs plan");
  assert.equal(svFeed.notes.absence_other, "family responsibility and other");
});

test("the fatigue-type loss is named for the tenant's driver", () => {
  assert.equal(lossLabel("fatigue", { driverVariant: "strain" }), "Workload strain");
  assert.equal(lossLabel("fatigue", { driverVariant: "duty-hours" }), "Fatigue");
  assert.equal(lossLabel("fatigue", null), "Fatigue");
  assert.equal(lossLabel("absence", { driverVariant: "strain" }), "Absence");
});

test("temperatures follow the tenant's units", async () => {
  const { temp } = await import("./format.js");
  assert.equal(temp(31.11, "imperial"), "88\u00b0F");
  assert.equal(temp(31.11, "metric"), "31\u00b0C");
  assert.equal(temp(null, "imperial"), "n/a");
});

test("the build refuses a feed that describes a person", { skip }, () => {
  const bad = structuredClone(feed);
  bad.groups.sites[0].crews[0].employee_id = 123;
  assert.ok(check("base", bad).some((p) => p.includes("employee_id")));
});

test("the build refuses pulse free text", { skip }, () => {
  const bad = structuredClone(feed);
  bad.drivers.pulse.comments = ["too tired to concentrate"];
  assert.ok(check("base", bad).some((p) => p.includes("free text")));
});

test("the build refuses figures for a suppressed crew", { skip }, () => {
  const bad = structuredClone(feed);
  const site = bad.groups.sites.find((s) => s.crews.some((c) => c.suppressed));
  const crew = site.crews.find((c) => c.suppressed);
  crew.capacity_ratio = 0.81;
  assert.ok(check("base", bad).some((p) => p.includes("suppressed") && p.includes("capacity_ratio")));
});

test("the build refuses a small crew that is not suppressed", { skip }, () => {
  const bad = structuredClone(feed);
  const crew = bad.groups.sites[0].crews.find((c) => !c.suppressed);
  crew.size = 3;
  assert.ok(check("base", bad).some((p) => p.includes("is not suppressed")));
});

test("percentages, hours and points read the way the canvas shows them", () => {
  assert.equal(pct(0.8762), "87.6%");
  assert.equal(pct(0.88, 0), "88%");
  assert.equal(pct(null), "n/a");
  assert.equal(hours(32510), "32,510 h");
  assert.equal(hours(-10), "\u221210 h");
  assert.equal(points(-0.7), "−0.7 pts");
  assert.equal(points(1.24), "+1.2 pts");
  assert.equal(points(-0.04), "0.0 pts");
});

test("dates are read as days, whatever the time zone", () => {
  assert.equal(dayMonth("2026-12-16"), "16 December");
  assert.equal(dayLabel("2026-12-28"), "Mon 28 Dec");
  assert.equal(dayLabel("2026-12-17"), "Thu 17 Dec");
});

test("the heatmap bands cut where the canvas does, and a day off has no band", () => {
  assert.equal(band(0.95).label, "92%+");
  assert.equal(band(0.92).label, "92%+");
  assert.equal(band(0.9).label, "88 to 92");
  assert.equal(band(0.85).label, "84 to 88");
  assert.equal(band(0.7).label, "under 84");
  assert.equal(band(null), null);
  assert.equal(BANDS.length, 4);
});

test("a screen shows only the losses the tenant measures", () => {
  assert.deepEqual(lossesFor({ drivers_measured: ["presenteeism", "absence", "disruption"] }),
    ["absence", "presenteeism", "disruption"]);
  if (feed) assert.ok(!lossesFor(feed).includes("heat"), "the base tenant does not measure heat");
});

test("the module sits under Capacity and names its groups screen from the tenant", () => {
  assert.equal(capacityModule.navGroup, "Capacity");
  assert.equal(capacityModule.enabledBy, "capacity");
  const groups = capacityModule.screens.find((s) => s.href === "/capacity/groups");
  assert.equal(groups.labelFrom, "groupLabel");
  assert.ok(capacityModule.guardrails.some((g) => /person/.test(g)));
});
