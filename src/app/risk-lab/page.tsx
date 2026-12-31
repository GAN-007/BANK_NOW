import Link from "next/link";
import type { Metadata } from "next";
import { syntheticRiskReport, riskTasks, type RiskExperiment } from "@/lib/risk-lab";
import "./risk-lab.css";

export const metadata: Metadata = {
  title: "Synthetic risk laboratory",
  description: "Reproducible, synthetic-only experiments in explainable credit and fraud risk.",
};

const pct = (n: number) => (n * 100).toFixed(1) + "%";
const decimal = (n: number) => n.toFixed(3);
const name = (s: string) => s.replaceAll("_", " ");
const modelName = (s: string) => s === "gradient_boosting" ? "Gradient boosting" : "Logistic regression";

function Experiment({ experiment }: { experiment: RiskExperiment }) {
  const selected = experiment.selected_model === "gradient_boosting" ? experiment.models.gradient_boosting : experiment.models.logistic_regression;
  const heldout = selected.test;
  const capacityExceeded = heldout.review_rate > syntheticRiskReport.validation_review_budget;
  const driftAlerts = experiment.drift.filter(f => f.status === "investigate").length;
  return (
    <section className="rl-experiment" aria-label={experiment.title}>
      <header className="rl-section-heading">
        <div><p className="rl-kicker">Chronological evaluation · {experiment.generated_events.toLocaleString()} simulated events</p>
        <h2>{experiment.title}</h2>
        <p>Validation-selected model: <strong>{modelName(experiment.selected_model)}</strong> · holdout prevalence {pct(heldout.prevalence)}</p></div>
        <span className="rl-tag">Synthetic outcomes</span>
      </header>
      <div className="rl-kpis">
        {[["Average precision",decimal(heldout.average_precision)],["Precision",pct(heldout.precision)],["Recall",pct(heldout.recall)],["Brier score",decimal(heldout.brier_score)]].map(([label,value])=>(
          <div key={label} className="rl-kpi"><span>{label}</span><strong>{value}</strong></div>
        ))}
      </div>
      <div className="rl-card">
        <h3>Time-based evaluation and leakage boundary</h3>
        <p>Freeze the training model, calibrate on later observations, then choose the review threshold on a separate validation period. Test data are never used for those choices. {experiment.label_delay_days > 0 ? "A 90-day credit outcome maturity embargo is enforced between periods." : "Synthetic fraud labels are observable on event day."} {experiment.unused_embargo_events.toLocaleString()} embargo events are excluded.</p>
        <div className="rl-scroll"><table><thead><tr><th>Partition</th><th>Event days</th><th>Last outcome day</th><th>Rows</th><th>Positive labels</th></tr></thead>
        <tbody>{(["train","calibration","validation_policy","test"] as const).map(key=>{const s=experiment.splits[key];return <tr key={key}><th scope="row">{name(key)}</th><td>{s.first_day}–{s.last_day}</td><td>{s.last_outcome_day}</td><td>{s.rows.toLocaleString()}</td><td>{s.positives.toLocaleString()}</td></tr>})}</tbody></table></div>
        <p className="rl-subtle">Leakage checks passed: explicit pre-outcome features, distinct IDs, chronological non-overlap and outcome maturity. Features: {experiment.feature_allowlist.map(name).join(", ")}.</p>
      </div>
      <div className="rl-card">
        <h3>Independent held-out comparison</h3>
        <p>Average precision (AP) is the primary selection metric. Trapezoidal PR-AUC is presented separately because interpolation conventions differ. Lower Brier scores indicate better probability accuracy.</p>
        <div className="rl-scroll"><table><thead><tr><th>Model</th><th>Validation AP</th><th>Test AP</th><th>PR-AUC</th><th>Precision</th><th>Recall</th><th>Brier</th><th>Raw Brier</th><th>Review rate</th></tr></thead>
        <tbody>{Object.entries(experiment.models).map(([key,m])=><tr key={key}><th scope="row">{modelName(key)} {key===experiment.selected_model&&<small> (selected)</small>}</th><td>{decimal(m.validation.average_precision)}</td><td>{decimal(m.test.average_precision)}</td><td>{decimal(m.test.pr_auc_trapezoidal)}</td><td>{pct(m.test.precision)}</td><td>{pct(m.test.recall)}</td><td>{decimal(m.test.brier_score)}</td><td>{decimal(m.uncalibrated_test_brier)}</td><td>{pct(m.test.review_rate)}</td></tr>)}</tbody></table></div>
        <div className={capacityExceeded?"rl-notice rl-notice--warn":"rl-notice"}>Validation-only review budget {pct(syntheticRiskReport.validation_review_budget)}; fixed threshold {decimal(heldout.threshold)}; actual test review rate {pct(heldout.review_rate)}. {capacityExceeded?"Capacity breach: investigate drift and staffing; no threshold is retuned on the test set.":"No capacity breach in this demonstration."}</div>
        <p className="rl-subtle">Held-out counts: {heldout.confusion.tp} true positive, {heldout.confusion.fp} false positive, {heldout.confusion.tn} true negative, {heldout.confusion.fn} false negative. A negative recommendation is not proof of safety.</p>
      </div>
      <div className="rl-columns">
        <div className="rl-card">
          <h3>Calibration reliability</h3>
          <p>Selected model: expected calibration error {decimal(heldout.ece)}. Bars compare mean predicted probability and observed event frequency in occupied probability bins.</p>
          <div className="rl-legend"><span className="rl-key rl-key--prediction">Predicted</span><span className="rl-key rl-key--observed">Observed</span></div>
          {heldout.calibration_bins.map(b=><div className="rl-bin" key={b.bin}>
            <span>{b.bin*10}–{(b.bin+1)*10}% <small>n={b.count}</small></span>
            <div><div className="rl-meter"><span className="rl-meter--prediction" style={{width:pct(b.mean_probability)}} /></div><div className="rl-meter"><span className="rl-meter--observed" style={{width:pct(b.observed_rate)}} /></div></div>
            <span>{pct(b.mean_probability)} / {pct(b.observed_rate)}</span>
          </div>)}
        </div>
        <div className="rl-card">
          <h3>Distribution shift monitoring</h3>
          <p>Population Stability Index (PSI), train versus test. Illustrative alert threshold {decimal(experiment.drift_alert_threshold)}; {driftAlerts} flagged feature{driftAlerts===1?"":"s"}. PSI is a signal, not proof of failure or fairness.</p>
          {experiment.drift.map(d=><div className="rl-drift" key={d.feature}><span>{name(d.feature)}</span><div className="rl-meter"><span className={d.status==="investigate"?"rl-meter--alert":"rl-meter--prediction"} style={{width:pct(Math.min(d.psi/.5,1))}} /></div><strong>{decimal(d.psi)} <small>{d.status==="investigate"?"Investigate":""}</small></strong></div>)}
        </div>
      </div>
      <div className="rl-card">
        <h3>Auditable synthetic review recommendations</h3>
        <p>Illustrative held-out cases, selected by index within review bands, never by their outcomes. Top three score changes show one feature replaced by its train median while holding others fixed. These are model sensitivities, not causality or reasons to decline.</p>
        <div className="rl-case-grid">{experiment.examples.map(c=><article key={c.id} className="rl-case">
          <div className="rl-case-top"><strong>{c.id}</strong><span className={c.recommendation==="HUMAN_REVIEW"?"rl-tag rl-tag--warn":"rl-tag"}>{name(c.recommendation).toLowerCase()}</span></div>
          <div className="rl-score">{pct(c.score)}<small> simulated probability · day {c.event_day}</small></div>
          <ul>{c.explanation.map(e=><li key={e.feature}><span>{name(e.feature)}: {decimal(e.value)} (ref {decimal(e.train_reference)})</span><strong>{e.score_change>=0?"+":""}{(e.score_change*100).toFixed(1)} pp</strong></li>)}</ul>
        </article>)}</div>
      </div>
    </section>
  );
}

export default function RiskLabPage() {
  return <main className="rl-shell">
    <nav className="rl-nav" aria-label="Risk laboratory navigation">
      <Link href="/sign-in" className="brand"><span className="brand-mark">B</span><strong>BANK NOW</strong></Link>
      <div><a href="#credit">Credit risk</a><a href="#fraud">Fraud risk</a><a href="/api/risk-lab">JSON evidence</a></div>
    </nav>
    <header className="rl-hero">
      <p className="rl-kicker">Open engineering demonstration · offline-generated evidence</p>
      <h1>Risk intelligence, explained.</h1>
      <p>A reproducible comparison of calibrated statistical learning models for synthetic credit and payment-risk events, with independent time-based evaluation and a human review boundary.</p>
      <div className="rl-banner"><strong>SIMULATION ONLY</strong> · No real customers or payments. No account lookup, approvals, declines, holds, transfers or live scoring. This lab never writes to the banking ledger.</div>
      <div className="rl-hero-facts"><span>2 experiments</span><span>4 fitted models</span><span>36,000 evaluated-partition events</span><span>Seed {syntheticRiskReport.seed}</span></div>
    </header>
    {riskTasks.map(({key,experiment})=><div key={key} id={key}><Experiment experiment={experiment}/></div>)}
    <footer className="rl-footer"><h2>Scope and limitations</h2><p>All feature relationships, outcome probabilities and late-period distribution shifts are synthetic. Metrics demonstrate experiment mechanics, not real banking efficacy, compliance, fairness or institutional performance. No customer data or employer data was used. The demo lacks independently validated production labels, fairness assessments and authorization for decisions. A regulated institution must independently evaluate these gates before real use.</p><p>Model evidence is generated offline with a fixed seed, pinned dependencies and a reproducible Python pipeline. <a href="/api/risk-lab">Inspect complete experiment metrics</a>. Reproduction instructions and model card are in the source repository.</p></footer>
  </main>;
}
