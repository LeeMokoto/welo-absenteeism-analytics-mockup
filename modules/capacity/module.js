/*
  Module definition: productive capacity.

  The share of planned crew hours that became effective work, and where the
  rest went: absence, fatigue or heat, and at-work impairment (presenteeism)
  as health losses, with stoppages and waiting kept apart as operational
  losses. Read at crew, site and tenant level from the tenant's capacity feed
  (model/build_capacity_feeds.py).

  The groups screen is labelled from the tenant (`labelFrom`), because a mine
  calls its groups crews, a grower field blocks and a service centre teams.
*/

export const capacityModule = {
  id: "capacity",
  label: "Productive capacity",
  summary:
    "How much of the planned crew time became effective work, what took the rest, and what the next two weeks look like.",
  enabledBy: "capacity",
  // The navigation group its screens sit in; see getNavigation in manifest.js.
  navGroup: "Capacity",
  home: "/capacity",
  screens: [
    { href: "/capacity", label: "Overview" },
    { href: "/capacity/groups", label: "Groups", labelFrom: "groupLabel" },
    { href: "/capacity/forecast", label: "Forecast" },
  ],
  agents: [],
  guardrails: [
    "Crews, sites and the tenant only. No screen shows a person, who was absent or who reported impairment.",
    "A crew under the tenant threshold carries its name and roster pattern and no figures, and site totals beside crew figures leave it out.",
    "Stoppages, breakdowns and waiting are operational losses and are never counted as health losses.",
    "Every figure says it is modelled while the tenant is synthetic, and the fatigue effect is applied only where the data shows a loss across its whole interval.",
  ],
};

export default capacityModule;
