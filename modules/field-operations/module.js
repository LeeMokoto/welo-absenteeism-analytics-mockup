/*
  Module definition: field operations.

  For an employer whose frontline works in the field: crews on day work and an
  after-hours standby roster, out of depots spread across regions, keeping a
  network and its substations running. The first tenant is an electricity
  distributor.

  One question, answered for three audiences, each with its own screen and only
  its own slice of the answer:

  - Operations: where will crews and the standby roster be short of qualified
    cover in the next two weeks? Roles and gaps, never people or reasons.
  - HR and finance: what is overtime costing, and how much of it is absence?
  - Occupational health: what is driving the absence, at cohort level, and
    which care pathway answers it?

  The screens read a synthetic model (model.js) and say so.
*/

export const fieldOperationsModule = {
  id: "fieldOperations",
  label: "Field operations",
  summary:
    "Crew and standby cover for the next two weeks, the overtime it costs, and the health causes behind it, by region and depot.",
  enabledBy: "fieldOperations",
  // The navigation group its screens sit in; see getNavigation in manifest.js.
  navGroup: "Drivers",
  home: "/field",
  screens: [
    { href: "/field", label: "Crew and standby cover" },
    { href: "/field/overtime", label: "Overtime and cost" },
    { href: "/field/health", label: "Occupational health", clinical: true },
  ],
  agents: [],
  guardrails: [
    "The cover screen shows roles and gaps by depot and shift. It never names a person and never says why anyone is off.",
    "Causes of absence are shown at ICD-10 chapter level, by region or depot, to occupational health roles only.",
    "A cell under the tenant threshold carries no figures and renders as n<5; where one cell in a row is suppressed, a second is withheld so the first cannot be recovered from the total.",
    "Injury on duty is counted apart and never added to sick leave.",
    "Care pathways are offered to a region or a depot, never pointed at a person.",
    "No individual flags, no Bradford-style scoring and no judgement of whether an absence is genuine.",
    "Every figure is synthetic and labelled modelled.",
  ],
};

export default fieldOperationsModule;
