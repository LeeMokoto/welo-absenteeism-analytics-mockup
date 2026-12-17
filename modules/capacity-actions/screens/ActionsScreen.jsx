"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { scopedStorageKey } from "@/lib/platform/tenants";
import { lossLabel } from "@/modules/capacity/format";
import { dayMonth, hours } from "@/modules/capacity/format";

/*
  Capacity actions: proposals waiting for a person, and past actions with what
  they were expected to return and what they measurably did.

  A decision here is held in this browser, per tenant: the demo has no actions
  store, and the screen says so rather than implying a decision was recorded
  anywhere else. Only a role that may approve sees the buttons.
*/

const STORAGE = "welo.capacity.decisions.v1";
const DRIVER = {
  absence: "Absence", fatigue: "Fatigue", heat: "Heat", presenteeism: "Presenteeism", acclimatization: "Acclimatization",
};

function statusOf(a, decisions) {
  if (a.status === "Waiting for approval" && decisions[a.key]) return decisions[a.key];
  if (a.status === "Measured") return a.result;
  return a.status;
}

const STATUS_CLASS = {
  "Waiting for approval": "is-waiting",
  Approved: "is-approved",
  Declined: "is-declined",
  Measuring: "is-measuring",
  Confirmed: "is-confirmed",
  Inconclusive: "is-inconclusive",
  Worse: "is-worse",
};

function Check({ ok, children }) {
  return (
    <li className={ok ? "is-ok" : "is-fail"}>
      <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true">
        {ok ? (
          <path d="M3 8.5l3 3 7-7" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
        ) : (
          <path d="M4 4l8 8M12 4l-8 8" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
        )}
      </svg>
      {children}
    </li>
  );
}

export default function ActionsScreen({ feed, tenant, canApprove, initial = null }) {
  const actions = feed.actions;
  const key = scopedStorageKey(STORAGE, tenant.key);
  const [decisions, setDecisions] = useState({});
  const [picked, setPicked] = useState(actions.some((a) => a.key === initial) ? initial : actions[0]?.key);

  useEffect(() => {
    try {
      setDecisions(JSON.parse(window.localStorage.getItem(key) || "{}"));
    } catch {
      /* nothing held, or storage unavailable: no decisions yet */
    }
  }, [key]);

  const decide = (k, value) => {
    const next = { ...decisions, [k]: value };
    setDecisions(next);
    try {
      window.localStorage.setItem(key, JSON.stringify(next));
    } catch {
      /* the decision holds for this page either way */
    }
  };

  const waiting = actions.filter((a) => statusOf(a, decisions) === "Waiting for approval");
  const waitingHours = waiting.reduce((n, a) => n + a.expected_hours_month, 0);
  const sel = actions.find((a) => a.key === picked) || actions[0];
  const selStatus = statusOf(sel, decisions);
  const group = tenant.groupLabel.toLowerCase();

  return (
    <>
      <div className="cap-head">
        <div>
          <h1 className="cap-title">Capacity actions</h1>
          <p className="cap-sub">Actions to recover capacity, from proposal to measured result</p>
        </div>
        <div className="cap-summary-pill">
          <span><strong>{waiting.length}</strong> waiting for approval</span>
          <span><strong>{hours(waitingHours)}</strong> a month if approved</span>
        </div>
      </div>

      <div className="cap-groups">
        <section aria-labelledby="ac-queue" className="cap-panel">
          <h2 id="ac-queue" className="cap-h2" style={{ margin: 0 }}>Actions</h2>
          <div className="cap-queue">
            {actions.map((a) => {
              const st = statusOf(a, decisions);
              return (
                <button key={a.key} type="button" className="cap-queue-item" aria-pressed={sel.key === a.key}
                  onClick={() => setPicked(a.key)}>
                  <span className="cap-queue-main">
                    <span className="cap-queue-meta">
                      {a.driver === "fatigue" ? lossLabel("fatigue", tenant) : DRIVER[a.driver] || a.driver} · {a.site}
                    </span>
                    <span className="cap-queue-title">{a.title}</span>
                  </span>
                  <span className="cap-queue-side">
                    <strong>{hours(a.measured_hours_month ?? a.expected_hours_month)}</strong>
                    <span className={`cap-status ${STATUS_CLASS[st] || ""}`}>{st}</span>
                  </span>
                </button>
              );
            })}
          </div>
          <p className="cap-foot">
            Hours are a month: measured where a result exists, expected otherwise.
          </p>
        </section>

        <aside aria-labelledby="ac-detail" className="cap-panel cap-detail">
          <span className={`cap-status ${STATUS_CLASS[selStatus] || ""}`}>{selStatus}</span>
          <h2 id="ac-detail">{sel.title}</h2>
          <p className="cap-sub" style={{ marginTop: 0 }}>
            {sel.site} · {sel.crews} {sel.crews === 1 ? tenant.groupSingular : group} · owner: {sel.owner}
            {sel.start ? ` · from ${dayMonth(sel.start)}` : ""}
          </p>

          {sel.why ? (
            <div className="cap-detail-why">
              <div className="cap-detail-kicker">Why</div>
              <div>{sel.why}</div>
            </div>
          ) : null}
          <div>
            <div className="cap-detail-kicker">What changes</div>
            <div className="cap-detail-text">{sel.change}</div>
          </div>
          <div className="cap-detail-row">
            <span>Expected recovery</span>
            <strong>{hours(sel.expected_hours_month)} a month</strong>
            <span className="cap-detail-range">range {hours(sel.expected_range[0])} to {hours(sel.expected_range[1])}</span>
          </div>
          {sel.measured_hours_month != null ? (
            <div className="cap-detail-row">
              <span>Measured</span>
              <strong>{hours(sel.measured_hours_month)} a month</strong>
              <span className="cap-detail-range">range {hours(sel.measured_range[0])} to {hours(sel.measured_range[1])}</span>
            </div>
          ) : null}
          <div>
            <div className="cap-detail-kicker">Measured by</div>
            <div className="cap-detail-text">
              {sel.measured_by}
              {sel.first_read ? ` First read ${dayMonth(sel.first_read)}.` : ""}
            </div>
          </div>
          <div>
            <div className="cap-detail-kicker">Checks</div>
            <ul className="cap-checks">
              <Check ok={sel.checks.crews_only}>Targets {group}, not named people</Check>
              <Check ok={sel.checks.min_group}>Every {tenant.groupSingular} has 5 or more people</Check>
              <Check ok>
                {sel.checks.clinical === "none"
                  ? "Uses no clinical data"
                  : `Uses no clinical data outside ${sel.checks.clinical}`}
              </Check>
            </ul>
          </div>

          {selStatus === "Waiting for approval" ? (
            canApprove ? (
              <div className="cap-decide">
                <button type="button" className="cap-button" onClick={() => decide(sel.key, "Approved")}>Approve</button>
                <button type="button" className="cap-button is-secondary" onClick={() => decide(sel.key, "Declined")}>
                  Decline
                </button>
              </div>
            ) : (
              <p className="cap-foot">Your role can review this action but not approve it.</p>
            )
          ) : null}
          {decisions[sel.key] && sel.status === "Waiting for approval" ? (
            <p className="cap-foot">
              {decisions[sel.key]} in this browser. The demo has no actions store, so the decision is not recorded
              anywhere else.{" "}
              <button type="button" className="cap-inline" onClick={() => decide(sel.key, undefined)}>Undo</button>
            </p>
          ) : null}
          {sel.status === "Measured" ? (
            <Link href="/actions/recovered" className="cap-link">See the measured result →</Link>
          ) : null}
          <p className="cap-foot">
            Proposed from the capacity model&apos;s findings and priced by running the model with and without the
            change. A person approves every action.
          </p>
        </aside>
      </div>
    </>
  );
}
