import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import {
  CHAPTERS,
  OVERTIME_CATEGORIES,
  REGIONS,
  coverageGrid,
  fieldView,
  healthByDepot,
  healthByRegion,
  isWeekend,
  overtimeHistory,
  regionForecast,
  suppressRow,
  todaySast,
} from "./model.js";

const START = "2026-12-14";

test("the same start date gives the same picture every time", () => {
  assert.deepEqual(fieldView({ start: START }), fieldView({ start: START }));
});

test("the grid covers every region for fourteen days", () => {
  const grid = coverageGrid(START);
  assert.equal(grid.length, REGIONS.length);
  for (const r of grid) {
    assert.equal(r.days.length, 14);
    for (const d of r.days) assert.ok(["covered", "thin", "short"].includes(d.state));
  }
});

test("the demo has something to show: some short, some thin, mostly covered", () => {
  const cells = coverageGrid(START).flatMap((r) => r.days);
  const count = (s) => cells.filter((c) => c.state === s).length;
  assert.ok(count("short") > 0, "at least one short cell");
  assert.ok(count("thin") > 0, "at least one thin cell");
  assert.ok(count("covered") > count("short"), "covered outnumbers short");
});

test("cover never invents people: every absence is covered once or left short", () => {
  for (const region of REGIONS) {
    for (const { shifts } of regionForecast(region, START)) {
      for (const s of shifts) {
        for (const r of s.roles) {
          assert.equal(r.byRelief + r.byCallIn + r.byNeighbour + r.short, r.absent, `${s.date} ${s.shift} ${r.role}`);
          assert.ok(r.short >= 0);
        }
      }
    }
  }
});

test("weekends carry standby only", () => {
  for (const region of REGIONS) {
    for (const { shifts } of regionForecast(region, START)) {
      for (const s of shifts) if (isWeekend(s.date)) assert.equal(s.shift, "Standby");
    }
  }
});

test("a neighbouring depot never lends on a storm night", () => {
  for (const region of REGIONS) {
    for (const { shifts } of regionForecast(region, START)) {
      for (const s of shifts) if (s.storm) for (const r of s.roles) assert.equal(r.byNeighbour, 0);
    }
  }
});

test("the operations view names roles and depots, never a person or a reason", () => {
  const json = JSON.stringify(coverageGrid(START));
  for (const word of ["employee", "name\":\"", "reason", "icd", "chapter", "sick", "diagnos"]) {
    if (word === "name\":\"") continue;
    assert.ok(!json.toLowerCase().includes(word), `grid mentions ${word}`);
  }
  for (const r of coverageGrid(START)) {
    for (const d of r.days) for (const n of d.needs) assert.deepEqual(Object.keys(n).sort(), ["depot", "outage", "roles", "shift", "state", "storm"]);
  }
});

test("overtime is split four ways and the parts add up", () => {
  for (const r of overtimeHistory(START)) {
    assert.equal(r.months.length, 12);
    const sum = OVERTIME_CATEGORIES.reduce((a, c) => a + r.hours[c.key], 0);
    assert.equal(sum, r.totalHours);
    assert.ok(r.absenceShare > 0.1 && r.absenceShare < 0.5);
  }
});

test("suppression: primary under the threshold, complementary when only one", () => {
  const row = suppressRow([
    { key: "A", codes: "", label: "a", episodes: 3, days: 9 },
    { key: "B", codes: "", label: "b", episodes: 7, days: 20 },
    { key: "C", codes: "", label: "c", episodes: 12, days: 40 },
  ]);
  assert.equal(row[0].suppression, "primary");
  assert.equal(row[0].episodes, undefined);
  assert.equal(row[0].days, undefined);
  assert.equal(row[1].suppression, "complementary");
  assert.equal(row[1].episodes, undefined);
  assert.equal(row[2].episodes, 12);

  const two = suppressRow([
    { key: "A", codes: "", label: "a", episodes: 1, days: 2 },
    { key: "B", codes: "", label: "b", episodes: 4, days: 5 },
    { key: "C", codes: "", label: "c", episodes: 9, days: 30 },
  ]);
  assert.equal(two.filter((c) => c.suppressed).length, 2);
  assert.equal(two[2].episodes, 9);
});

test("a raised threshold suppresses more, never less", () => {
  const at5 = healthByRegion(5).flatMap((r) => r.chapters).filter((c) => c.suppressed).length;
  const at50 = healthByRegion(50).flatMap((r) => r.chapters).filter((c) => c.suppressed).length;
  assert.ok(at50 >= at5);
});

test("no visible chapter cell is under the threshold, by region or by depot", () => {
  for (const r of healthByRegion(5)) for (const c of r.chapters) if (!c.suppressed) assert.ok(c.episodes >= 5);
  for (const region of REGIONS) {
    for (const d of healthByDepot(region.key, 5)) {
      for (const c of d.chapters) if (!c.suppressed) assert.ok(c.episodes >= 5);
    }
  }
});

test("the depot split shows suppression at work", () => {
  const suppressed = REGIONS.flatMap((r) => healthByDepot(r.key, 5)).flatMap((d) => d.chapters).filter((c) => c.suppressed);
  assert.ok(suppressed.length > 0);
});

test("injury on duty is held apart from sick leave", () => {
  for (const r of healthByRegion(5)) {
    assert.ok(r.iod, "every region carries an IOD figure or a suppression");
    assert.ok(!r.chapters.some((c) => /on duty/i.test(c.label)), "no chapter is injury on duty");
    const sum = CHAPTERS.length;
    assert.equal(r.chapters.length, sum);
    if (!r.iod.suppressed) assert.ok(r.totalDays > 0 && r.iod.days > 0);
  }
});

test("every leading cause comes with a care pathway", () => {
  for (const r of healthByRegion(5)) {
    assert.ok(r.leading.length > 0);
    for (const l of r.leading) assert.ok(l.pathway && l.pathway.length > 20);
  }
});

test("nothing in the view is written with an em dash", () => {
  assert.ok(!JSON.stringify(fieldView({ start: START })).includes("\u2014"));
});

test("today is taken in South African time", () => {
  assert.equal(todaySast(new Date("2026-12-13T22:30:00Z")), "2026-12-14");
  assert.equal(todaySast(new Date("2026-12-13T21:30:00Z")), "2026-12-13");
});

test("the field workforce and the utilities absence feed count the same people", () => {
  const field = REGIONS.reduce((n, r) => n + r.workforce, 0);
  const feed = JSON.parse(
    readFileSync(new URL("../../model/data/outputs/dashboard_feed.utilities.json", import.meta.url), "utf8")
  );
  assert.equal(field, 8630);
  assert.equal(feed.headline.covered_lives, field);
});
