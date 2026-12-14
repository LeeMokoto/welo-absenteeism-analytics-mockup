import SectionHeader from "@/modules/sick-leave/components/SectionHeader";
import Metric from "@/modules/sick-leave/components/Metric";
import { num, pct } from "@/modules/sick-leave/format";
import { CurrencyName, CurrencyNote, Money } from "@/components/platform/Currency";
import { suppressionLabel, suppressionReason, visibleTotals } from "../suppression";

/*
  Absence outcomes and ROI, ported from the standalone dashboard.

  Reporting only. The lever panel and the enrolment projection that lived on the
  standalone screen do not travel with it: operating the model forwards is a
  different mode from reporting on it and belongs in its own destination.

  Three deliberate differences from the standalone screen.

  1. The quarterly seasonality bars are gone. Their values were hardcoded in the
     standalone markup and the feed carries no seasonality at all, so porting
     them would ship invented figures into the platform.

  2. The per-cohort addressable saving is not shown. The feed computes it as 20%
     of the 90 day cost while the headline figure is a share of the annual cost,
     so the two are not the same measure and must not sit in one table. The
     cohort breakdown here uses exposure and share of exposure, which are
     unambiguous. Unifying the basis is a pipeline change, not a screen change.

  3. Model metrics and provenance are shown, because an ROI claim is only as
     good as the model behind it and the platform commits to withdrawing a model
     that falls below its baseline.
*/

export default function AbsenceOutcomesScreen({ portfolio }) {
  const h = portfolio.headline || {};
  const metrics = portfolio.model_metrics || {};
  const reg = metrics.regression || {};
  const clf = metrics.classification || {};
  const provenance = portfolio.data_provenance || [];
  const cohorts = (portfolio.cohorts || {}).cohort_load || [];
  const covered = portfolio.covered_cohort || {};
  const assume = (portfolio.hr_ops || {}).assumptions || {};
  const threshold = portfolio.suppression_threshold ?? 5;

  const exposure = h.absence_cost_exposure_rand || 0;
  const saving = h.projected_addressable_saving_rand || 0;
  const share = exposure ? (saving / exposure) * 100 : 0;

  // Every figure in the reconciliation below comes from the same set: the
  // cohorts actually shown. The first version of this note paired the full
  // covered count with a total that silently excluded suppressed rows, which
  // was both wrong on its face and the route by which a suppressed cohort's
  // headcount could be recovered: stated total minus visible rows.
  const shown = visibleTotals(cohorts, "cost_exposure_rand");
  const cohortTotal = shown.measure;
  const unassigned = (h.covered_lives || 0) - (covered.count || 0);

  return (
    <section>
      <SectionHeader title="Outcomes and ROI" sub="What the exposure is, and what is addressable" />

      <div className="grid grid-3">
        <Metric
          label="Annual absence exposure"
          value={<Money zar={exposure} compact />}
          unit={<><CurrencyName />, indicative</>}
          hover={
            <>
              {num(h.predicted_absent_days_annual)} predicted absent days at a day rate of{" "}
              <Money zar={assume.day_rate_rand} />.
            </>
          }
        />
        <Metric
          label="Projected addressable saving"
          value={<Money zar={saving} compact />}
          unit={<><CurrencyName />, indicative, annual</>}
        />
        <Metric
          label="Share of exposure"
          value={pct(share, 1)}
          unit="addressable at the benchmark"
        />
      </div>
      {/* The derivation, in the numbers the feed actually used. It used to say
          "a benchmark reduction applied to the high-risk band" while the code
          multiplied total exposure by a bare constant, so the sentence was
          true of how the figure was once worked out and not of how it was
          being computed. Reading it off the feed means it cannot drift again.

          Two shapes, because the pipeline supports two bases and the wrong
          sentence for a basis is worse than no sentence. On a band basis the
          figures are worth stating: a minority of people carrying most of the
          days is the whole argument for targeting them. On a whole-workforce
          basis there is nothing to state, since the share is all of it, and
          printing "100% of covered lives carry 100% of the days" would be
          arithmetic with nothing in it. Which one renders is decided by the
          feed's own basis field, so the screen cannot claim a targeting the
          pipeline did not do. */}
      <div className="demo-note indicative long" style={{ marginTop: 10 }}>
        Projected, not yet measured.{" "}
        {h.addressable_reduction == null ? (
          <>A benchmark reduction applied to predicted absence.</>
        ) : h.addressable_basis === "covered_workforce" ? (
          <>
            A {pct(h.addressable_reduction * 100, 0)} reduction in predicted absence across all{" "}
            {num(h.covered_lives)} covered lives, which is{" "}
            {pct(h.addressable_share_of_exposure * 100, 1)} of exposure. A benchmark applied to the
            whole workforce, not a result read off the risk bands.
          </>
        ) : (
          <>
            A {pct(h.addressable_reduction * 100, 0)} reduction applied to the high and critical
            risk bands, which are {pct((h.covered_lives ? (portfolio.covered_cohort?.high_or_critical_count || 0) / h.covered_lives : 0) * 100, 1)}{" "}
            of covered lives and carry {pct(h.addressable_band_share * 100, 1)} of predicted absent
            days. That is {pct(h.addressable_share_of_exposure * 100, 1)} of exposure.
          </>
        )}
      </div>

      <div className="section">
        <div className="card">
          <div className="card-title">Exposure against addressable saving</div>
          <p className="card-note">
            {num(h.predicted_absent_days_annual)} predicted absent days a year across{" "}
            {num(h.covered_lives)} covered lives.
          </p>
          <Bar label="Current annual absence exposure" value={exposure} max={exposure} tone="baseline" />
          <Bar label="Projected addressable saving" value={saving} max={exposure} tone="saving" />
          <div className="demo-note indicative" style={{ marginTop: 14 }}>
            The saving is a projection from a benchmark, not an outcome that has been measured.
            Measured outcomes need a baseline period and a comparison, which arrive with the
            control centre.
          </div>
        </div>
      </div>

      <div className="section">
        <div className="card">
          <div className="card-title">Where the exposure sits</div>
          <p className="card-note">
            By operational load. Cohorts under {threshold} carry no figures.
          </p>
          <table className="data">
            <thead>
              <tr>
                <th>Cohort</th>
                <th>Covered</th>
                <th>Days, annual</th>
                <th>Annual exposure</th>
                <th>{shown.withheld ? "Share of shown" : "Share of cohort exposure"}</th>
                <th>Days / head / yr</th>
              </tr>
            </thead>
            <tbody>
              {cohorts.map((c) =>
                c.suppressed ? (
                  <tr key={c.key}>
                    <td><strong>{c.label}</strong></td>
                    <td><span className="nlt5">{suppressionLabel(c)}</span></td>
                    <td colSpan={4} className="caption">
                      {suppressionReason(c, threshold)}
                    </td>
                  </tr>
                ) : (
                  <tr key={c.key}>
                    <td><strong>{c.label}</strong></td>
                    <td>{num(c.count)}</td>
                    <td>{num(c.predicted_absent_days_annual)}</td>
                    <td><Money zar={c.cost_exposure_rand} compact /></td>
                    <td>
                      {cohortTotal
                        ? pct(((c.cost_exposure_rand || 0) / cohortTotal) * 100, 1)
                        : "n/a"}
                    </td>
                    <td>{c.absent_days_per_head_annual}</td>
                  </tr>
                )
              )}
            </tbody>
          </table>
          {shown.withheld > 0 ? (
            <div className="indicative" style={{ marginTop: 10 }}>
              {shown.withheld === 1 ? "One cohort is" : `${shown.withheld} cohorts are`} not
              shown. The rows above cover {num(shown.count)} lives and{" "}
              <Money zar={cohortTotal} compact /> of exposure, and no total is given for the cohorts that
              are withheld: publishing one would give a suppressed figure away by subtraction.
            </div>
          ) : unassigned > 0 ? (
            <div className="indicative" style={{ marginTop: 10 }}>
              The cohort lens covers {num(shown.count)} lives, <Money zar={cohortTotal} compact /> of
              exposure. The remaining {num(unassigned)} lives come from the public benchmark set
              and carry none of this tenant&apos;s cohort attributes, which is why the rows above
              do not add up to the headline.
            </div>
          ) : null}
        </div>
      </div>

      <div className="section grid grid-2">
        <div className="card">
          <div className="card-title">The model behind these figures</div>
          <p className="card-note">
            An ROI figure is only as good as the model that produced it, so the model's own
            measures are reported beside it.
          </p>
          <table className="data">
            <tbody>
              <tr><td>Training rows</td><td>{num(reg.n_train)}</td></tr>
              <tr><td>Mean absolute error, days</td><td>{reg.cv_mae}</td></tr>
              <tr><td>R squared</td><td>{reg.cv_r2}</td></tr>
              <tr><td>Mean absence, days</td><td>{reg.target_mean}</td></tr>
              <tr><td>Balanced accuracy, bands</td><td>{clf.cv_balanced_accuracy}</td></tr>
              <tr><td>ROC AUC, macro</td><td>{clf.cv_roc_auc_macro_ovr}</td></tr>
            </tbody>
          </table>
          <div className="demo-note indicative" style={{ marginTop: 10 }}>
            Cross-validated on the training cohort, which is not a backtest: there is no
            held-out period, because the extract carries no time axis. The solution design
            requires a tenant model to clear a naive baseline on its own history before it
            serves predictions, and to be withdrawn if it falls below that baseline. Neither
            the backtest nor the withdrawal path is built, and nothing on this screen is gated
            by them.
          </div>
        </div>

        <div className="card cream">
          <div className="card-title">Provenance and assumptions</div>
          <p className="card-note">What the model was trained on, and what the cost figures rest on.</p>
          <table className="data">
            <thead>
              <tr><th>Training source</th><th>Rows</th></tr>
            </thead>
            <tbody>
              {provenance.map((p) => (
                <tr key={p.source}>
                  <td style={{ whiteSpace: "normal" }}>{p.source}</td>
                  <td>{num(p.rows)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="card-note" style={{ marginTop: 14, marginBottom: 0 }}>
            {num(assume.work_days_per_year)} work days per year at a day rate of{" "}
            <Money zar={assume.day_rate_rand} />.
            <span className="demo-note"> No client data has been used to train this model.</span>
          </p>
          <CurrencyNote />
        </div>
      </div>
    </section>
  );
}

function Bar({ label, value, max, tone }) {
  const width = max ? Math.max(1, (value / max) * 100) : 0;
  return (
    <div style={{ display: "grid", gap: 6, marginTop: 14 }}>
      <div style={{ display: "flex", justifyContent: "space-between", gap: 12 }}>
        <span className="caption">{label}</span>
        {/* The bar's width is a ratio of two Rand figures, so it is the same
            ratio in either currency and stays computed on the server. Only the
            label converts. */}
        <span className="caption"><Money zar={value} /></span>
      </div>
      <div className="bar-track" style={{ height: 18 }}>
        <div
          className={"bar-fill" + (tone === "saving" ? "" : " soft")}
          style={{ width: `${width}%` }}
        />
      </div>
    </div>
  );
}
