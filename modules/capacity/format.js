/*
  Formatting for the productive capacity screens.

  Deterministic on purpose: no toLocaleString or Intl, whose output depends on
  the runtime's locale data and differs between the server render and the
  browser. Dates in the feed are ISO days and are read as UTC, so a day never
  shifts with the reader's time zone.
*/

const MONTHS = ["January", "February", "March", "April", "May", "June", "July",
  "August", "September", "October", "November", "December"];
const DAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];

function utc(iso) {
  const [y, m, d] = String(iso).split("-").map(Number);
  return new Date(Date.UTC(y, m - 1, d));
}

export function groupInt(value) {
  const n = Math.round(Number(value) || 0);
  // A true minus sign, which lines up with the digits and reads as a number.
  const sign = n < 0 ? "\u2212" : "";
  return sign + Math.abs(n).toString().replace(/\B(?=(\d{3})+(?!\d))/g, ",");
}

/* A share as a percentage: 0.8762 -> "87.6%". Missing stays missing. */
export function pct(share, digits = 1) {
  if (share == null || !Number.isFinite(Number(share))) return "n/a";
  return (Number(share) * 100).toFixed(digits) + "%";
}

/* Hours, whole and grouped: 32510 -> "32,510 h". */
export function hours(n) {
  if (n == null) return "n/a";
  return groupInt(n) + " h";
}

/* A change in points, with a true minus sign: -0.7 -> "−0.7 pts". */
export function points(n, unit = " pts") {
  if (n == null || !Number.isFinite(Number(n))) return "n/a";
  const v = Number(n);
  const body = Math.abs(v).toFixed(1);
  if (body === "0.0") return "0.0" + unit;
  return (v < 0 ? "−" : "+") + body + unit;
}

/* "2026-12-16" -> "16 December". */
export function dayMonth(iso) {
  const d = utc(iso);
  return `${d.getUTCDate()} ${MONTHS[d.getUTCMonth()]}`;
}

/* "2026-12-16" -> "16 Dec". */
export function dayShort(iso) {
  const d = utc(iso);
  return `${d.getUTCDate()} ${MONTHS[d.getUTCMonth()].slice(0, 3)}`;
}

/* "2026-12-16" -> "Wed". */
export function weekday(iso) {
  return DAYS[utc(iso).getUTCDay()];
}

/* "2026-08-20" -> "Thursday". */
export function weekdayLong(iso) {
  return ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"][utc(iso).getUTCDay()];
}

/* "2026-12-16" -> "Wed 16 Dec". */
export function dayLabel(iso) {
  return `${weekday(iso)} ${dayShort(iso)}`;
}

/* A temperature in the tenant's units: 31.1 C -> "88°F" or "31°C". */
export function temp(c, units = "metric", digits = 0) {
  if (c == null || !Number.isFinite(Number(c))) return "n/a";
  const v = units === "imperial" ? Number(c) * 1.8 + 32 : Number(c);
  return v.toFixed(digits) + (units === "imperial" ? "\u00b0F" : "\u00b0C");
}

/* A change in temperature in the tenant's units: 1 C -> 1.8 F. */
export function tempDelta(c, units = "metric") {
  return units === "imperial" ? Number(c) * 1.8 : Number(c);
}

/*
  The heatmap's four bands, the same cut points as the canvas. `null` is a day
  the crew was not rostered.
*/
export const BANDS = [
  { min: 0.92, label: "92%+", color: "#E6DFD3", ink: "var(--ink)" },
  { min: 0.88, label: "88 to 92", color: "#F0B2A6", ink: "var(--ink)" },
  { min: 0.84, label: "84 to 88", color: "#D9695A", ink: "#FFFFFF" },
  { min: -Infinity, label: "under 84", color: "#9E2A1E", ink: "#FFFFFF" },
];

export function band(ratio) {
  if (ratio == null) return null;
  return BANDS.find((b) => ratio >= b.min);
}

/* The losses, in the order and colours the canvas uses. */
export const LOSS_META = {
  absence: { label: "Absence", color: "#C0392B" },
  fatigue: { label: "Fatigue", color: "#E0796B" },
  heat: { label: "Heat", color: "#E59A5C" },
  presenteeism: { label: "Presenteeism", color: "#F0B2A6" },
  disruption: { label: "Disruption", color: "#B9B2A8", operational: true },
};

/*
  A loss's name for a tenant. The fatigue-type loss is named for the tenant's
  driver where it is not fatigue: an office's workload strain.
*/
const LOSS_LABEL_BY_VARIANT = { strain: { fatigue: "Workload strain" } };

export function lossLabel(key, tenant) {
  return LOSS_LABEL_BY_VARIANT[tenant?.driverVariant]?.[key] || LOSS_META[key]?.label || key;
}

/* The losses a tenant actually measures, in display order. */
export function lossesFor(feed) {
  const measured = new Set(feed?.drivers_measured || []);
  return Object.keys(LOSS_META).filter((k) => measured.has(k));
}
