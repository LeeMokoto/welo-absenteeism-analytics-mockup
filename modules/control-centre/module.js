/*
  Module definition: control centre.

  Next phase in the solution design, and built in the demo tenant first. It
  stays off for every tenant by default and is enabled only once the actions
  store and the outbound task integration have passed their delta test, which
  is why the manifest flag defaults to false and the route 404s without it.

  What is built here runs against a mocked actions store, because this tenant
  has no VPC to put a private database inside. The shape of the records is not
  mocked: every one refers to a cohort and carries no employee key.
*/

export const controlCentreModule = {
  id: "control-centre",
  label: "Control centre",
  summary:
    "Act on cohorts and measure whether it worked. Interventions, playbooks, alert rules and outcomes, all at cohort level, with targeting held to stricter rules than reporting and measurement held to comparators frozen in advance.",
  enabledBy: "controlCentre",
  // Its cohort screens read the absence portfolio and series.
  requires: ["absence"],
  // The navigation group its screens sit in; see getNavigation in manifest.js.
  navGroup: "Act",
  home: "/control-centre",
  screens: [
    { href: "/control-centre", label: "Interventions" },
    { href: "/control-centre/playbooks", label: "Playbooks" },
    { href: "/control-centre/alerts", label: "Alert rules" },
    { href: "/control-centre/briefing", label: "Briefing" },
    { href: "/control-centre/proposals", label: "Proposals" },
  ],
  agents: ["playbook", "planner", "reviewer"],
  guardrails: [
    "Every record refers to a cohort. No record carries an employee key, and the store strips individual fields rather than trusting its callers.",
    "Targeting is stricter than reporting: at most two dimensions, never a protected attribute, never condition data.",
    "Age is a reporting dimension and is not a targeting dimension. Reporting on a protected attribute is a client decision with a raised minimum cohort size; targeting on one is not available at any threshold.",
    "An intervention cannot name a cohort that is suppressed, or one below the tenant threshold.",
    "Outcomes are reported as an observed difference against comparable cohorts, never as proof that an intervention caused it, and no single percentage improvement is published: the targeted change, the comparator change and the difference are all shown so the reader does the comparison.",
    "Comparators freeze when an intervention is created, from the other reportable cohorts of its dimension. There is no fallback to a live list: an intervention with none is reported as unmeasurable rather than compared against cohorts chosen once the answer is known.",
    "Cohort membership freezes at the baseline period, so a measurement is of a before and an after rather than of two different groups of people.",
    "Outcomes are measured from actual absence, never from the model that selected the cohort. Measuring an intervention with its own targeting model would report a success whenever the model revised its view.",
    "A cohort under the threshold is withheld for every period of its series, because one visible period beside a withheld one leaks the withheld count through the difference.",
    "Alert rules are scoped with the same rules as an intervention target, and no alert names a cohort under the threshold: a rule across a dimension skips what it cannot report on and says how many.",
    "Rules watch rates and averages, never counts. A rule on a count fires because a cohort is large rather than because it is unwell.",
    "The actions store is mocked in this tenant and the interface says so, rather than letting a walkthrough imply a durable record was filed.",
    "A playbook carries no target of its own: it inherits the intervention's, so a plan cannot reach a wider group than the record it hangs off.",
    "No playbook step names a person, and no step may be a disciplinary action, an attendance-management action, surveillance of a person, or an employment consequence attached to a health measure. A draft that contains one is refused with the step named.",
    "Every playbook step that counts names a measure the platform actually reports, so a plan can be closed out against something rather than declared a success.",
    "The agent drafts and a person decides. The approver is never the drafter, checked by identity and not only by role, because POPIA section 71 restricts decisions based solely on automated processing.",
    "Where no agent key is configured, a plan is assembled from a template and labelled template rather than agent, on the record and in the interface. The governance does not depend on a model, so neither does demonstrating it, and a template never passes as a model draft.",
    "An outbound task exists only for a step of an approved playbook, and a status of approved with no recorded approval is not an approval. Sending needs the create permission, never the approve one: approval decides whether a task may leave, and releasing it belongs to the people doing the work.",
    "The individual and refused-language screens run again when a task is sent, not only when the playbook was written, because the text can have been edited in between.",
    "A step sends once. Two tasks for one step means somebody does the work twice, so the store refuses a duplicate as well as the interface.",
    "A task goes to a queue, never to a named person, and nothing actually leaves this tenant: the record, the response and the confirmation all say so.",
    "An agent's proposal is priced and cohort-level, and it is only ever a draft. No agent tool approves, books or sends; the person who asked for a draft cannot approve it, a rejection carries its reason, and the prediction cannot be edited after drafting, so the track record compares what was promised with what was delivered.",
    "The proposals track record leads with whether there are enough closed cases to judge, uses the median rather than the mean so one large booking cannot carry it, and records a loss as a negative saving rather than dropping it.",
    "The briefing composes what the other screens publish and reaches into nothing richer, so it cannot say more than they do. It leads with what needs a person, carries the outcome caveat in full because it gets forwarded, and names how many cohorts a rule could not evaluate.",
  ],
};

export default controlCentreModule;
