import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync, statSync } from "node:fs";
import { dirname, join, relative, sep } from "node:path";
import { fileURLToPath } from "node:url";

/*
  The productive capacity screens never read like people monitoring.

  Capacity is measured for crews, teams and route groups from rosters, output
  and an anonymous pulse. Two kinds of copy would undo that in one line:

  1. Monitoring. Office work is where keystroke, screen and calendar tools are
     sold, and the service tenant promises none of them. These words may only
     appear in a sentence that says they are not used.
  2. Scoring people. No screen ranks, scores or names a person, so the words
     that do (a productivity score, a leaderboard, "per employee") have no
     place in the copy.

  Scope: the capacity modules and their routes, the screens a prospect sees.
*/

const HERE = dirname(fileURLToPath(import.meta.url));
const ROOT = join(HERE, "..", "..");
const SCANNED = [
  "modules/capacity/screens",
  "modules/capacity-drivers/screens",
  "modules/capacity-actions/screens",
  "app/(shell)/capacity",
  "app/(shell)/drivers",
  "app/(shell)/actions",
];

// Allowed only in a line that denies them.
const MONITORING = /\b(keystrokes?|screen time|screenshots?|idle time|mouse|webcam|email|calendars?)\b/i;
const DENIAL = /\b(no|never|not|none|nor)\b/i;

const SCORING = [
  /productivity score/i,
  /leaderboard/i,
  /\bper employee\b/i,
  /\branked? (people|employees|staff|workers)\b/i,
  /\bslack(ing|ers?)\b/i,
  /\bunderperform(ers|ing)\b/i,
];

function files(dir) {
  const abs = join(ROOT, dir);
  let out = [];
  for (const name of readdirSync(abs)) {
    const p = join(abs, name);
    if (statSync(p).isDirectory()) out = out.concat(files(relative(ROOT, p)));
    else if (/\.(jsx?|mjs)$/.test(name) && !/\.test\./.test(name)) out.push(p);
  }
  return out;
}

const SOURCES = SCANNED.flatMap(files).map((p) => ({ path: relative(ROOT, p).split(sep).join("/"), text: readFileSync(p, "utf8") }));

test("the scan finds the capacity screens", () => {
  assert.ok(SOURCES.length >= 12, `only ${SOURCES.length} files scanned`);
  assert.ok(SOURCES.some((s) => s.path.endsWith("StrainDriver.jsx")));
});

test("monitoring words appear only where the copy says they are not used", () => {
  const hits = [];
  for (const { path, text } of SOURCES) {
    text.split("\n").forEach((line, i) => {
      if (MONITORING.test(line) && !DENIAL.test(line)) hits.push(`${path}:${i + 1}: ${line.trim()}`);
    });
  }
  assert.deepEqual(hits, []);
});

test("no copy scores or ranks people", () => {
  const hits = [];
  for (const { path, text } of SOURCES) {
    for (const re of SCORING) {
      const m = text.match(re);
      if (m) hits.push(`${path}: ${m[0]}`);
    }
  }
  assert.deepEqual(hits, []);
});
