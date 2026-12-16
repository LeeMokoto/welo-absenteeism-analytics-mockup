/*
  Module definition: capacity drivers.

  What took the capacity the overview says was lost: absence, the fatigue-type
  driver that fits the tenant's work, and at-work impairment from the pulse.
  Reads the tenant's capacity feed, so it is on wherever productive capacity
  is. The fatigue page is labelled from the tenant (`labelFrom`): fatigue and
  rosters for a mine, hours of service for a fleet, workload strain for a
  service centre.
*/

export const capacityDriversModule = {
  id: "capacityDrivers",
  label: "Capacity drivers",
  summary: "Absence, fatigue and at-work impairment: where each costs capacity, and what drives it.",
  enabledBy: "capacity",
  navGroup: "Drivers",
  home: "/drivers/absence",
  screens: [
    { href: "/drivers/absence", label: "Absence" },
    // One of these two, by the tenant's driver: roster fatigue, or heat.
    { href: "/drivers/fatigue", label: "Fatigue", labelFrom: "driverLabel", exceptVariant: ["heat"] },
    { href: "/drivers/heat", label: "Heat and acclimatization", onlyVariant: ["heat"] },
    { href: "/drivers/pulse", label: "Presenteeism pulse" },
  ],
  agents: [],
  guardrails: [
    "Crews and sites only. No page shows who was absent, who is fatigued or who answered the pulse.",
    "Pulse results appear only for crews with 5 or more answers, and free text never for groups under 10.",
    "Fatigue is scored at crew level from roster patterns. Causes of absence by condition stay in the occupational health screens.",
  ],
};

export default capacityDriversModule;
