/*
  Module definition: capacity actions.

  The control centre's capacity view: proposals to recover capacity, waiting
  for a person to approve them, and past actions with what they were expected
  to return and what they measurably did.

  Needs both productive capacity (for the figures) and the control centre (for
  the right to act). The control centre is off for a real tenant until its
  actions store has passed review, and so, therefore, is this.
*/

export const capacityActionsModule = {
  id: "capacityActions",
  label: "Capacity actions",
  summary: "Actions to recover capacity, from proposal to measured result.",
  enabledBy: "capacity",
  requires: ["controlCentre"],
  navGroup: "Act",
  home: "/actions",
  screens: [
    { href: "/actions", label: "Capacity actions" },
    { href: "/actions/recovered", label: "Capacity recovered" },
  ],
  agents: [],
  guardrails: [
    "Every action targets crews of 5 or more people, never a named person.",
    "No action uses clinical data outside occupational health.",
    "A person approves every action.",
    "A result counts as recovered only when its whole interval is above zero, measured against comparison crews fixed at the start.",
  ],
};

export default capacityActionsModule;
