/*
  Stage the original static absenteeism dashboard into public/ so Vercel serves
  it alongside the Next.js sick-leave app.

  Why this exists: once the repo is built as a Next.js project, Next owns routing
  and the root index.html is ignored. Copying it (and only the assets it actually
  loads) under public/absenteeism/ makes it reachable at /absenteeism, so one
  deployment serves both dashboards.

  The relative paths inside index.html (config/*.js and model/data/outputs/*.js)
  are preserved by mirroring the same directory structure, so the HTML needs no
  edits and there is one source of truth in the repo.

  Runs automatically before the build (npm "prebuild" lifecycle). The output
  directory is generated and git-ignored.
*/

import { copyFileSync, mkdirSync, rmSync, existsSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import vm from "node:vm";
import { fileURLToPath } from "node:url";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
const DEST = join(ROOT, "public", "absenteeism");

// Source path (relative to the repo root) -> destination path (relative to DEST).
// Destinations mirror the source layout so index.html's relative refs resolve.
const FILES = [
  ["index.html", "index.html"],
  ["config/industry.js", "config/industry.js"],
  ["config/agents.js", "config/agents.js"],
  // Only the .js feed variants are loaded by the page (they set window.WELO_FEED).
  // The .json copies and predictions.csv are for the pipeline, not the browser.
  ["model/data/outputs/dashboard_feed.js", "model/data/outputs/dashboard_feed.js"],
  ["model/data/outputs/dashboard_feed.manufacturing.js", "model/data/outputs/dashboard_feed.manufacturing.js"],
  ["model/data/outputs/dashboard_feed.logistics.js", "model/data/outputs/dashboard_feed.logistics.js"],
  ["model/data/outputs/dashboard_feed.hospitality.js", "model/data/outputs/dashboard_feed.hospitality.js"],
];

/*
  The feeds go out with their per-person sections removed.

  The pipeline's feed carries one record per employee (`individuals`) and a
  per-employee work list (`intervention_queue`). The dashboard no longer
  shows either: the product reports on crews, teams and other groups only,
  never a health-based score for a person. Hiding the screen is not enough,
  because a staged feed is a file anyone can open, so the records are taken
  out of the copy the browser loads. The source feed is left as it is for the
  pipeline.
*/
const FEED = /dashboard_feed(\.[a-z]+)?\.js$/;
const PER_PERSON = ["individuals", "intervention_queue"];

function aggregateFeed(src) {
  const sandbox = { window: {} };
  vm.runInNewContext(readFileSync(src, "utf8"), sandbox);
  const feed = sandbox.window.WELO_FEED;
  if (!feed || typeof feed !== "object") {
    throw new Error(`stage-static-dashboard: ${src} did not set window.WELO_FEED.`);
  }
  for (const key of PER_PERSON) delete feed[key];
  return (
    "// Staged by scripts/stage-static-dashboard.mjs: aggregate sections only.\n" +
    `window.WELO_FEED = ${JSON.stringify(feed)};\n`
  );
}

rmSync(DEST, { recursive: true, force: true });

let copied = 0;
const missing = [];
for (const [from, to] of FILES) {
  const src = join(ROOT, from);
  if (!existsSync(src)) {
    missing.push(from);
    continue;
  }
  const dst = join(DEST, to);
  mkdirSync(dirname(dst), { recursive: true });
  if (FEED.test(from)) writeFileSync(dst, aggregateFeed(src));
  else copyFileSync(src, dst);
  copied++;
}

// Point the staged copy at this deployment's own agent routes, so the AI panels
// work with no ?api= parameter. config/agents.js reads
// `params.get('api') || window.WELO_API_BASE`, so an explicit ?api=<url> still
// wins: that is how you switch to the full Python service on Cloud Run, which
// additionally serves the what-if scoring this deployment cannot.
//
// Applied to the generated copy only; the source index.html stays untouched and
// keeps working standalone from a bucket.
const SAME_ORIGIN_BASE = "/api/absenteeism";
const indexPath = join(DEST, "index.html");
if (existsSync(indexPath)) {
  const html = readFileSync(indexPath, "utf8");
  const marker = '<script src="config/agents.js"';
  if (!html.includes(marker)) {
    console.warn(
      "stage-static-dashboard: could not find the agents.js tag; the staged dashboard will need ?api=<url> to reach the agents."
    );
  } else {
    writeFileSync(
      indexPath,
      html.replace(
        marker,
        `<script>window.WELO_API_BASE = window.WELO_API_BASE || ${JSON.stringify(SAME_ORIGIN_BASE)};</script>\n` +
          marker
      )
    );
    console.log(`stage-static-dashboard: pointed the staged copy at ${SAME_ORIGIN_BASE}.`);
  }
}

if (missing.length) {
  // Do not fail the build: the sick-leave app is independent of these files.
  // A missing feed only degrades the absenteeism page, which handles it.
  console.warn(`stage-static-dashboard: missing ${missing.length} file(s): ${missing.join(", ")}`);
}
console.log(`stage-static-dashboard: staged ${copied} file(s) into public/absenteeism.`);
