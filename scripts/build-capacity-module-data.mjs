/*
  Build the productive capacity module's data from the model's capacity feeds.

  Reads model/data/outputs/capacity_feed.<tenant>.json for each tenant this
  build carries (tenantsToBuild in lib/platform/tenants.js) and writes them to
  modules/capacity/data/feeds.js, keyed by tenant. A tenant with no capacity
  feed yet is left out, and its capacity screens are not offered: the module
  is switched on per tenant in DEMO_TENANTS as each tenant's feed lands.

  The feed is checked on the way in rather than trusted:

  - nothing in it may describe a person (no employee or person keys, no
    individual records);
  - a crew under the suppression threshold may carry its name and roster
    pattern and nothing else.

  Either failure stops the build, because a screen cannot un-show a figure
  that reached the browser.

  WELO_CAPACITY_DATA_OUT redirects the output, so tests can run the build
  without rewriting the module the rest of the suite reads.
*/

import { existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { tenantsToBuild } from "../lib/platform/tenants.js";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
const DEST = process.env.WELO_CAPACITY_DATA_OUT || join(ROOT, "modules", "capacity", "data", "feeds.js");
const feedPath = (key) => join(ROOT, "model", "data", "outputs", `capacity_feed.${key}.json`);

const PERSON_KEYS = /^(employee|person|individual|row_id|staff_id|driver_id|worker)/i;
// Pulse free text may only ever show for groups of 10 or more, and the demo
// carries none, so a feed holding any is refused outright.
const FREE_TEXT_KEYS = /(comment|free_text|verbatim|answer_text|remarks)/i;

function matchingKeys(value, pattern, at = []) {
  if (Array.isArray(value)) return value.flatMap((v, i) => matchingKeys(v, pattern, [...at, i]));
  if (value && typeof value === "object") {
    return Object.entries(value).flatMap(([k, v]) => [
      ...(pattern.test(k) ? [[...at, k].join(".")] : []),
      ...matchingKeys(v, pattern, [...at, k]),
    ]);
  }
  return [];
}

export function check(key, feed) {
  const problems = [
    ...matchingKeys(feed, PERSON_KEYS).map((p) => `${key}: per-person field ${p}`),
    ...matchingKeys(feed, FREE_TEXT_KEYS).map((p) => `${key}: pulse free text ${p}`),
  ];
  const threshold = feed.suppression_threshold ?? 5;
  for (const site of feed.groups?.sites || []) {
    for (const crew of site.crews || []) {
      if (crew.suppressed) {
        const extra = Object.keys(crew).filter((k) => !["name", "pattern", "suppressed"].includes(k));
        if (extra.length) problems.push(`${key}: suppressed ${site.name} ${crew.name} carries ${extra.join(", ")}`);
      } else if (!(crew.size >= threshold)) {
        problems.push(`${key}: ${site.name} ${crew.name} has ${crew.size} people and is not suppressed`);
      }
    }
  }
  return problems;
}

function main() {
  const feeds = {};
  for (const t of tenantsToBuild(process.env)) {
    const src = feedPath(t.key);
    if (!existsSync(src)) {
      console.warn(`build-capacity-data: no capacity feed for ${t.key}; its capacity screens are not offered.`);
      continue;
    }
    const feed = JSON.parse(readFileSync(src, "utf8"));
    const problems = check(t.key, feed);
    if (problems.length) {
      console.error(`build-capacity-data: refused.\n${problems.join("\n")}`);
      process.exit(1);
    }
    feeds[t.key] = feed;
  }

  mkdirSync(dirname(DEST), { recursive: true });
  writeFileSync(
    DEST,
    "/*\n  GENERATED FILE. Do not edit by hand.\n" +
      "  Produced by scripts/build-capacity-module-data.mjs from the model's capacity feeds.\n" +
      "  Crew and site aggregates only. Server-side only: pages read one tenant\n" +
      "  through lib/platform/tenantContext.js.\n*/\n" +
      "export const capacityFeeds = " +
      JSON.stringify(feeds) +
      ";\n"
  );
  const keys = Object.keys(feeds);
  console.log(`build-capacity-data: wrote ${keys.length ? keys.join(", ") : "no tenants"}.`);
}

if (import.meta.url === `file://${process.argv[1]}`) main();
