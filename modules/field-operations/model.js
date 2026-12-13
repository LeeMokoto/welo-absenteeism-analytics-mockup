/*
  Field operations: the synthetic model behind the three field screens.

  Built for an electricity distributor: field crews and substations, on day
  work and an after-hours standby roster, spread across regions. One view for
  three audiences, each of whom gets only its own slice:

  1. Operations: crew and standby cover. Region against date, for the next two
     weeks: which depots will be short of qualified cover for a critical role,
     on day work or on the standby roster. Roles and gaps only. Nothing here
     says why anyone is off.
  2. HR and finance: overtime. The last twelve months of overtime split by why
     it was worked (absence cover, faults and storms, theft and vandalism
     repairs, planned maintenance), by region, plus what the cover forecast
     will cost in call-in overtime.
  3. Occupational health: cause. Sick leave by ICD-10 chapter at region level,
     with the n<5 suppression the other modules use, the exposure context of
     field and substation work, and the care pathway each leading cause points
     to. Injury on duty is counted apart and never added to sick leave.

  Everything here is synthetic. Regions are named for the provinces they
  serve, so a room of distribution people recognises the map; the depots under
  them, the headcounts and every figure are modelled from directional
  assumptions, generated from a fixed seed so the same screen shows the same
  picture every time it is opened. Nothing is a client's data, and the screens
  say so.

  Pure functions with no imports, so the rules can be tested without a page.
*/

// ---------------------------------------------------------------------------
// The shape of the operation
// ---------------------------------------------------------------------------

/*
  Two kinds of shift. Day work runs in normal hours. Standby covers after hours:
  the people on it are at home and called out to faults, so a standby slot left
  empty means faults in that area wait longer to be switched and restored.
*/
export const SHIFTS = ["Day", "Standby"];

/*
  Hours a covered shift costs on overtime. A day shift is nine hours; a standby
  night is costed at the hours of call-out it averages, which is modelled.
*/
export const COVER_HOURS = { Day: 9, Standby: 8 };

/*
  The critical roles at a depot. A role is critical when a fault cannot be made
  safe or restored without it. `day` and `standby` are the headcount on each,
  before the depot's size scales the day figure.
*/
export const ROLES = [
  { key: "leader", label: "Team leader", day: 1, standby: 1 },
  { key: "operator", label: "Authorised operator (switching)", day: 2, standby: 1 },
  { key: "electrician", label: "Electrician (faults)", day: 4, standby: 2 },
  { key: "linesman", label: "Line mechanic", day: 4, standby: 1 },
  { key: "protection", label: "Protection technician (substations)", day: 2, standby: 1 },
];

export function roleHeadcount(role, depot, shift) {
  if (shift === "Standby") return role.standby;
  return Math.max(1, Math.round(role.day * depot.size));
}

/*
  The regions, named for the provinces they serve. Under each, three depots by
  area, which are modelled and not any distributor's real depot list. Every
  other field is a modelling knob:

  - `workforce`: the modelled field and substation workforce in the region,
    used to size the overtime and sick leave figures.
  - `absence`: a multiplier on the base absence rate.
  - `storms`: day offsets into the horizon with a thunderstorm warning. On those
    days the after-hours call-in pool is already out on faults, so it has less
    to give to absence cover.
  - `outage`: an illustrative planned substation outage, as day offsets, which
    draws operators and protection technicians off the relief pool.
  - `ohMix`: multipliers on the ICD-10 chapter mix.
  - `iodRate`: injuries on duty per head per year.
*/
const AREAS = ["North", "Central", "South"];

export const REGIONS = [
  {
    key: "gauteng", name: "Gauteng", workforce: 2150, absence: 1.15, sizes: [1.25, 1.2, 1.0],
    storms: [1, 2, 6, 9], outage: { depot: "Central", from: 3, to: 5 },
    ohMix: { F: 1.35, M: 1.05 }, theft: 1.6, iodRate: 0.010,
  },
  {
    key: "mpumalanga", name: "Mpumalanga", workforce: 1480, absence: 1.05, sizes: [1.0, 1.1, 0.9],
    storms: [1, 5, 9, 10], outage: { depot: "North", from: 8, to: 11 },
    ohMix: { M: 1.2, J: 1.15 }, theft: 1.2, iodRate: 0.012,
  },
  {
    key: "limpopo", name: "Limpopo", workforce: 1260, absence: 1.3, sizes: [0.9, 0.95, 0.8],
    storms: [3, 4, 10, 11], outage: null,
    ohMix: { M: 1.3, I: 1.15 }, theft: 0.9, iodRate: 0.014,
  },
  {
    key: "kwazulu-natal", name: "KwaZulu-Natal", workforce: 1720, absence: 1.0, sizes: [1.05, 1.15, 1.0],
    storms: [0, 6, 7, 12], outage: { depot: "South", from: 10, to: 12 },
    ohMix: { F: 1.15, A: 1.2 }, theft: 1.3, iodRate: 0.011,
  },
  {
    key: "free-state", name: "Free State", workforce: 980, absence: 0.9, sizes: [0.85, 0.9, 0.8],
    storms: [2, 8, 13], outage: null,
    ohMix: { E: 1.2, I: 1.1 }, theft: 0.8, iodRate: 0.009,
  },
  {
    key: "north-west", name: "North West", workforce: 1040, absence: 1.1, sizes: [0.9, 0.85, 0.9],
    storms: [4, 5, 11], outage: { depot: "North", from: 1, to: 2 },
    ohMix: { M: 1.15, K: 1.1 }, theft: 1.1, iodRate: 0.012,
  },
].map((r) => ({
  ...r,
  depots: AREAS.map((area, i) => ({
    key: `${r.key}-${area.toLowerCase()}`,
    name: `${r.name} ${area}`,
    area,
    size: r.sizes[i],
  })),
}));

export function regionByKey(key) {
  return REGIONS.find((r) => r.key === key) || null;
}

export const HORIZON_DAYS = 14;

// Base probability that a person on a critical role is off on a given shift,
// before the region's multiplier. About 3.5%, rising to over 4.5% in the
// heaviest regions: in the range South African field and technical workforces
// report for unplanned absence. Directional.
export const BASE_ABSENCE = 0.035;

// Overtime at time and a half on a modelled hourly rate for a technical field
// workforce. Not the client's pay scale.
export const BASE_HOURLY_RAND = 260;
export const OVERTIME_HOURLY_RAND = Math.round(BASE_HOURLY_RAND * 1.5);

// ---------------------------------------------------------------------------
// A seeded random stream, so a screen shows the same picture every time
// ---------------------------------------------------------------------------

function hash(text) {
  let h = 2166136261;
  for (let i = 0; i < text.length; i++) {
    h ^= text.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return h >>> 0;
}

export function rng(seedText) {
  let a = hash(String(seedText));
  return function next() {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function binomial(n, p, next) {
  let k = 0;
  for (let i = 0; i < n; i++) if (next() < p) k++;
  return k;
}

// ---------------------------------------------------------------------------
// Dates
// ---------------------------------------------------------------------------

const DAY_MS = 86400000;

// An ISO date (YYYY-MM-DD) for day `offset` after `start`.
export function addDays(start, offset) {
  const d = new Date(`${start}T00:00:00Z`);
  return new Date(d.getTime() + offset * DAY_MS).toISOString().slice(0, 10);
}

const WEEKDAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

export function dayLabel(iso) {
  const d = new Date(`${iso}T00:00:00Z`);
  return `${WEEKDAYS[d.getUTCDay()]} ${d.getUTCDate()} ${MONTHS[d.getUTCMonth()]}`;
}

export function isWeekend(iso) {
  const day = new Date(`${iso}T00:00:00Z`).getUTCDay();
  return day === 0 || day === 6;
}

// Today in South African time, as an ISO date.
export function todaySast(now = new Date()) {
  return new Date(now.getTime() + 2 * 3600000).toISOString().slice(0, 10);
}

// ---------------------------------------------------------------------------
// Layer 1: crew and standby cover
// ---------------------------------------------------------------------------

function inOutage(region, depot, dayIndex) {
  const o = region.outage;
  return Boolean(o && o.depot === depot.area && dayIndex >= o.from && dayIndex <= o.to);
}

function stormDay(region, dayIndex) {
  return region.storms.includes(dayIndex);
}

/*
  Relief at no overtime. On day work: qualified people on the depot's day
  roster who are not tied to a crew. On standby: the second name on the
  standby list for the line roles, already paid a standby allowance. A planned
  substation outage takes operators and protection technicians off day relief
  while it runs, and a storm night has no second standby: they are already out
  on faults.
*/
export function reliefOn(region, depot, roleKey, dayIndex, shift = "Day") {
  if (shift === "Standby") {
    if (stormDay(region, dayIndex)) return 0;
    return ["electrician", "linesman"].includes(roleKey) ? 1 : 0;
  }
  const base = ["electrician", "linesman", "operator"].includes(roleKey) ? 1 : 0;
  const scaled = depot.size >= 1.1 ? base + 1 : base;
  if (inOutage(region, depot, dayIndex) && ["operator", "protection"].includes(roleKey)) return 0;
  return scaled;
}

/*
  Call-in capacity: qualified people off shift who can be called in on
  overtime, per role per date, before rest rules run out. On a storm day the
  after-hours pool is already out on faults, so standby call-in drops to none
  for the line roles.
*/
export function callInOn(region, depot, roleKey, shift, dayIndex) {
  const base = roleKey === "leader" ? 1 : roleKey === "protection" ? 1 : 1;
  if (shift === "Standby" && stormDay(region, dayIndex) && ["electrician", "linesman"].includes(roleKey)) return 0;
  return base;
}

/*
  The cover forecast for one depot: every shift in the horizon, and for each
  critical role the forecast absences and how they get covered.

  - relief: from the day roster or the second standby name, at no overtime.
  - call-in: someone qualified and off shift, on overtime. The shift is covered,
    but thinly, and it costs overtime.
  - neighbour: borrowed from another depot in the region, on overtime and with
    travel. Covered, but it thins the neighbour.
  - short: nobody qualified is left. The crew goes out short, or the standby
    slot stays empty. Counted, never priced.

  Each shift has its own relief; call-in is per shift.
*/
export function depotForecast(region, depot, start, horizon = HORIZON_DAYS) {
  const shifts = [];
  for (let d = 0; d < horizon; d++) {
    const date = addDays(start, d);
    for (const shift of SHIFTS) {
      const relief = Object.fromEntries(ROLES.map((r) => [r.key, reliefOn(region, depot, r.key, d, shift)]));
      const next = rng(`${depot.key}|${d}|${shift}`);
      const weekend = isWeekend(date);
      // Weekend day work is skeleton crews only: the standby roster carries it.
      if (shift === "Day" && weekend) continue;
      const roles = ROLES.map((role) => {
        const head = roleHeadcount(role, depot, shift);
        // Standby after a long day, and storm days, run a little higher.
        const lift = (shift === "Standby" ? 1.15 : 1) * (stormDay(region, d) ? 1.1 : 1);
        const absent = binomial(head, Math.min(0.5, BASE_ABSENCE * region.absence * lift), next);
        let left = absent;
        const byRelief = Math.min(left, relief[role.key]);
        relief[role.key] -= byRelief;
        left -= byRelief;
        const byCallIn = Math.min(left, callInOn(region, depot, role.key, shift, d));
        left -= byCallIn;
        return { role: role.key, label: role.label, headcount: head, absent, byRelief, byCallIn, short: left };
      });
      shifts.push({
        dayIndex: d,
        date,
        shift,
        storm: stormDay(region, d),
        outage: inOutage(region, depot, d),
        roles,
      });
    }
  }
  return shifts;
}

const STATE_RANK = { covered: 0, thin: 1, short: 2 };

// The worse of two cover states.
export function worse(a, b) {
  return STATE_RANK[a] >= STATE_RANK[b] ? a : b;
}

/*
  A region's forecast, with the gaps one depot cannot fill offered to its
  neighbours. A neighbour can lend a person for a role only if that person is
  not already needed at home: one loan per role per neighbour per shift, and
  never on a storm night, when every depot keeps its own people.
*/
export function regionForecast(region, start, horizon = HORIZON_DAYS) {
  const byDepot = region.depots.map((depot) => ({ depot, shifts: depotForecast(region, depot, start, horizon) }));
  const key = (s) => `${s.dayIndex}|${s.shift}`;
  const index = new Map();
  for (const { depot, shifts } of byDepot) for (const s of shifts) index.set(`${depot.key}|${key(s)}`, s);

  for (const { depot, shifts } of byDepot) {
    for (const s of shifts) {
      for (const r of s.roles) {
        r.byNeighbour = 0;
        r.lentBy = [];
        if (r.short === 0 || s.storm) continue;
        for (const other of region.depots) {
          if (other.key === depot.key || r.short === 0) continue;
          const theirs = index.get(`${other.key}|${key(s)}`);
          const role = theirs?.roles.find((x) => x.role === r.role);
          // A depot with its own gap in this role, or that already lent one, keeps its people.
          if (!role || role.absent > 0 || role.lent) continue;
          role.lent = true;
          r.short -= 1;
          r.byNeighbour += 1;
          r.lentBy.push(other.name);
        }
      }
    }
  }

  return byDepot.map(({ depot, shifts }) => ({
    depot,
    shifts: shifts.map((s) => {
      const short = s.roles.reduce((a, r) => a + r.short, 0);
      const overtime = s.roles.reduce((a, r) => a + r.byCallIn + r.byNeighbour, 0);
      return {
        ...s,
        roles: s.roles.map(({ lent, ...r }) => r),
        state: short > 0 ? "short" : overtime > 0 ? "thin" : "covered",
        coverHours: overtime * COVER_HOURS[s.shift],
      };
    }),
  }));
}

/*
  The grid: region against date. A cell is as bad as the worst shift at any
  of the region's depots that day. Its detail lists the shifts that need
  anything, with roles only: never a person, never a reason.
*/
export function coverageGrid(start, horizon = HORIZON_DAYS) {
  return REGIONS.map((region) => {
    const depots = regionForecast(region, start, horizon);
    const days = [];
    for (let d = 0; d < horizon; d++) {
      const date = addDays(start, d);
      const own = depots.flatMap(({ depot, shifts }) =>
        shifts.filter((s) => s.dayIndex === d).map((s) => ({ ...s, depot }))
      );
      days.push({
        date,
        storm: stormDay(region, d),
        outage: own.some((s) => s.outage),
        state: own.reduce((acc, s) => worse(acc, s.state), "covered"),
        needs: own
          .filter((s) => s.state !== "covered")
          .map((s) => ({
            depot: s.depot.name,
            shift: s.shift,
            state: s.state,
            storm: s.storm,
            outage: s.outage,
            roles: s.roles
              .filter((r) => r.byCallIn > 0 || r.byNeighbour > 0 || r.short > 0)
              .map(({ role, label, byCallIn, byNeighbour, lentBy, short }) => ({ role, label, byCallIn, byNeighbour, lentBy, short })),
          })),
      });
    }
    const all = depots.flatMap((x) => x.shifts);
    return {
      key: region.key,
      name: region.name,
      depots: region.depots.map((d) => d.name),
      outage: region.outage
        ? { depot: `${region.name} ${region.outage.depot}`, from: addDays(start, region.outage.from), to: addDays(start, region.outage.to) }
        : null,
      days,
      shortShifts: all.filter((s) => s.state === "short").length,
      shortStandby: all.filter((s) => s.state === "short" && s.shift === "Standby").length,
      thinShifts: all.filter((s) => s.state === "thin").length,
      coverHours: all.reduce((a, s) => a + s.coverHours, 0),
    };
  });
}

// ---------------------------------------------------------------------------
// Layer 2: overtime
// ---------------------------------------------------------------------------

export const OVERTIME_CATEGORIES = [
  { key: "absence", label: "Absence cover" },
  { key: "faults", label: "Faults and storms" },
  { key: "theft", label: "Theft and vandalism repairs" },
  { key: "maintenance", label: "Planned maintenance" },
];

/*
  Twelve months of overtime by region, split by why it was worked. About 240
  overtime hours a head a year for a field workforce on standby, directional.
  Summer storms lift fault work from October to March, winter peak load lifts
  it again from May to August, winter illness lifts absence cover, and theft
  repairs follow the region's theft knob. The split is what turns one overtime
  bill into something HR and finance can act on: only the absence cover share
  is addressable by anything in this product.
*/
export function overtimeHistory(start, months = 12) {
  const end = new Date(`${start}T00:00:00Z`);
  const periods = [];
  for (let m = months; m >= 1; m--) {
    const d = new Date(Date.UTC(end.getUTCFullYear(), end.getUTCMonth() - m, 1));
    periods.push({ label: `${MONTHS[d.getUTCMonth()]} ${d.getUTCFullYear()}`, month: d.getUTCMonth() });
  }
  return REGIONS.map((region) => {
    const next = rng(`overtime|${region.key}`);
    const perHead = 240 / 12;
    const rows = periods.map(({ label, month }) => {
      const winter = [4, 5, 6, 7].includes(month);
      const summer = [9, 10, 11, 0, 1, 2].includes(month);
      const jitter = () => 0.9 + next() * 0.2;
      const absence = region.workforce * perHead * 0.27 * region.absence * (winter ? 1.2 : 1) * jitter();
      const faults = region.workforce * perHead * 0.38 * (summer ? 1.3 : winter ? 1.1 : 0.8) * jitter();
      const theft = region.workforce * perHead * 0.13 * region.theft * jitter();
      const maintenance = region.workforce * perHead * 0.22 * (summer ? 0.85 : 1.15) * jitter();
      return {
        month: label,
        hours: {
          absence: Math.round(absence),
          faults: Math.round(faults),
          theft: Math.round(theft),
          maintenance: Math.round(maintenance),
        },
      };
    });
    const totals = Object.fromEntries(
      OVERTIME_CATEGORIES.map((c) => [c.key, rows.reduce((a, r) => a + r.hours[c.key], 0)])
    );
    const totalHours = Object.values(totals).reduce((a, b) => a + b, 0);
    return {
      key: region.key,
      name: region.name,
      workforce: region.workforce,
      months: rows,
      hours: totals,
      rand: Object.fromEntries(Object.entries(totals).map(([k, v]) => [k, v * OVERTIME_HOURLY_RAND])),
      totalHours,
      totalRand: totalHours * OVERTIME_HOURLY_RAND,
      absenceShare: totals.absence / totalHours,
    };
  });
}

// What the cover forecast will cost in call-in and borrowed overtime, by region.
export function forecastCover(grid) {
  return grid.map((r) => ({
    key: r.key,
    name: r.name,
    coverHours: r.coverHours,
    coverRand: r.coverHours * OVERTIME_HOURLY_RAND,
    shortShifts: r.shortShifts,
    shortStandby: r.shortStandby,
  }));
}

// ---------------------------------------------------------------------------
// Layer 3: occupational health
// ---------------------------------------------------------------------------

/*
  ICD-10 chapters, at chapter level only, as the sick leave module holds them.
  `share` is the chapter's share of sick leave episodes in a field technical
  workforce, `days` the mean days per episode. Directional.
*/
export const CHAPTERS = [
  { key: "J", codes: "J00-J99", label: "Respiratory", share: 0.24, days: 2.6 },
  { key: "M", codes: "M00-M99", label: "Musculoskeletal", share: 0.19, days: 5.0 },
  { key: "R", codes: "R00-R99", label: "Symptoms not elsewhere classified", share: 0.12, days: 1.8 },
  { key: "K", codes: "K00-K93", label: "Digestive", share: 0.09, days: 2.2 },
  { key: "F", codes: "F00-F99", label: "Mental and behavioural", share: 0.08, days: 7.8 },
  { key: "I", codes: "I00-I99", label: "Circulatory", share: 0.06, days: 5.2 },
  { key: "S", codes: "S00-T98", label: "Injury off duty", share: 0.08, days: 6.1 },
  { key: "A", codes: "A00-B99", label: "Infectious", share: 0.09, days: 3.0 },
  { key: "E", codes: "E00-E90", label: "Endocrine and metabolic", share: 0.05, days: 4.0 },
];

// Episodes per head per year. Directional.
export const EPISODES_PER_HEAD = 0.95;

/*
  Exposure context: the standard profile of field and substation work. To be
  confirmed with each region's occupational health team; it is the same list
  everywhere on purpose, because inventing a region-specific one would be a
  claim.
*/
export const EXPOSURES = [
  "Working at height on poles, towers and structures",
  "Electrical shock and arc flash on live networks",
  "Heat, sun and storms on outdoor work",
  "Long driving distances, and broken sleep on standby",
  "Security risk on sites where theft and vandalism are common",
];

/*
  The care pathway a leading cause points to. Cohort level: a pathway is
  offered to a region or a depot, never pointed at a person. Field staff rarely
  reach a clinic in working hours, so most of these go to the depot.
*/
export const PATHWAYS = {
  J: "Respiratory care: a flu vaccination drive at depots before winter, and a check of vehicle and depot ventilation.",
  M: "Musculoskeletal care: a biokineticist-led back and shoulder programme for line and cable work, and a review of pole, ladder and manual handling.",
  F: "Mental health: EAP outreach to depots, trauma debriefing after security incidents, and a fatigue review of the standby roster.",
  I: "Chronic care: blood pressure screening on mobile clinic visits to depots, with follow-up for anyone already on treatment.",
  E: "Chronic care: glucose and weight screening on mobile clinic visits to depots, with a dietitian referral route.",
  K: "Primary care: gastro screening, and a check of water and food on long field days.",
  A: "Infection control: a vaccination drive before winter and a hygiene review of shared vehicles and depots.",
  R: "Primary care: a better first diagnosis, so these episodes land in a real chapter.",
  S: "Safety and wellness: off-duty injury prevention through the wellness programme.",
};

/*
  Suppression, the same rule the other modules apply.

  Primary: a cell under the threshold carries no figures. Complementary: when a
  row has exactly one primary suppression and shows its total, the smallest
  reportable cell is withheld too, so the suppressed one cannot be recovered by
  subtracting the visible cells from the total.
*/
export function suppressRow(cells, threshold = 5) {
  const out = cells.map((c) =>
    c.episodes < threshold ? { ...c, suppressed: true, suppression: "primary", suppressed_below: threshold } : { ...c }
  );
  const primary = out.filter((c) => c.suppression === "primary").length;
  if (primary === 1) {
    const candidates = out.filter((c) => !c.suppressed).sort((a, b) => a.episodes - b.episodes);
    if (candidates[0]) {
      candidates[0].suppressed = true;
      candidates[0].suppression = "complementary";
    }
  }
  return out.map((c) =>
    c.suppressed
      ? { key: c.key, codes: c.codes, label: c.label, suppressed: true, suppression: c.suppression, suppressed_below: c.suppressed_below ?? threshold }
      : c
  );
}

function chapterCounts(seedText, heads, mix) {
  const next = rng(seedText);
  const weights = CHAPTERS.map((c) => c.share * (mix[c.key] || 1));
  const total = weights.reduce((a, b) => a + b, 0);
  return CHAPTERS.map((c, i) => {
    const expected = heads * EPISODES_PER_HEAD * (weights[i] / total);
    const episodes = Math.max(0, Math.round(expected * (0.85 + next() * 0.3)));
    const days = Math.round(episodes * c.days * (0.9 + next() * 0.2));
    return { key: c.key, codes: c.codes, label: c.label, episodes, days };
  });
}

/*
  Sick leave by chapter, per region, for the last twelve months, with injury
  on duty held apart. IOD days are recorded under COIDA and never counted as
  sick leave: they do not draw on the BCEA entitlement, and counting them twice
  would inflate the very figure occupational health is asked to act on.
*/
export function healthByRegion(threshold = 5) {
  return REGIONS.map((region) => {
    const cells = chapterCounts(`oh|${region.key}`, region.workforce, region.ohMix || {});
    const reportable = suppressRow(cells, threshold);
    const visible = reportable.filter((c) => !c.suppressed);
    const leading = [...visible].sort((a, b) => b.days - a.days).slice(0, 2);
    const next = rng(`iod|${region.key}`);
    const iodCases = Math.round(region.workforce * region.iodRate * (0.8 + next() * 0.4));
    const iod =
      iodCases < threshold
        ? { suppressed: true, suppression: "primary", suppressed_below: threshold }
        : { cases: iodCases, days: Math.round(iodCases * (9 + next() * 6)) };
    return {
      key: region.key,
      name: region.name,
      workforce: region.workforce,
      chapters: reportable,
      totalEpisodes: cells.reduce((a, c) => a + c.episodes, 0),
      totalDays: cells.reduce((a, c) => a + c.days, 0),
      leading: leading.map((c) => ({ key: c.key, label: c.label, codes: c.codes, pathway: PATHWAYS[c.key] })),
      iod,
    };
  });
}

/*
  The same, one region split by depot. A depot is a small group, so much of
  this table is suppressed, which is the point of showing it: the rule holds
  however finely someone slices the data.
*/
export function healthByDepot(regionKey, threshold = 5) {
  const region = regionByKey(regionKey);
  if (!region) return [];
  const sizeTotal = region.depots.reduce((a, d) => a + d.size, 0);
  // Roughly a fifth of a region's field workforce sits at its three main
  // depots; the rest is spread over smaller service points.
  return region.depots.map((depot) => {
    const heads = Math.round((region.workforce * 0.06 * depot.size * 3) / sizeTotal);
    const cells = chapterCounts(`oh|${depot.key}`, heads, region.ohMix || {});
    return { depot: depot.name, heads, chapters: suppressRow(cells, threshold) };
  });
}

// ---------------------------------------------------------------------------
// Everything, for one request
// ---------------------------------------------------------------------------

export function fieldView({ start, threshold = 5 } = {}) {
  const from = start || todaySast();
  const grid = coverageGrid(from);
  return {
    start: from,
    end: addDays(from, HORIZON_DAYS - 1),
    horizonDays: HORIZON_DAYS,
    dates: Array.from({ length: HORIZON_DAYS }, (_, i) => addDays(from, i)),
    roles: ROLES.map(({ key, label }) => ({ key, label })),
    grid,
    overtime: overtimeHistory(from),
    cover: forecastCover(grid),
    health: healthByRegion(threshold),
    exposures: EXPOSURES,
    overtimeRate: OVERTIME_HOURLY_RAND,
    threshold,
  };
}
