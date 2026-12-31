# Model card — BANK NOW synthetic risk laboratory

**Research demonstration, not financial advice, production scoring, real banking or automated lending/fraud action.** All input data, labels and observed shifts are generated locally from explicit stochastic functions. No real customer, employer, account, transaction, payment or personal data is used. The public Next.js demo exposes only a checked-in static experiment artifact and precomputed examples. No user inputs, account queries, scoring or database writes are possible on these routes.

## Reproduce

Python 3.12 with pinned dependencies; run from repository root:
```bash
python -m venv .venv
source .venv/bin/activate
pip install -r risk_lab/requirements.txt
python -m risk_lab.pipeline
python -m risk_lab.pipeline --verify
python -m unittest risk_lab.test_pipeline
```

The generated artifact is `src/lib/risk-lab/report.json` (dataset hashes, seed, versions, model settings, all partition counts, test metrics, calibration bins, confusion matrices, drift and example sensitivities). Re-execution actually trains all four models; JSON numbers are rounded at ten decimal places. Exact generation is expected under the pinned environment. Platform-specific floating-point differences should be reported rather than silently overwriting evidence. No pickle files or credentials are used or included.

## Population and methodology

Each experiment generates 100 events per synthetic day with independent IDs. Positive outcome probabilities are sampled from explicitly constructed latent functions with nonlinear interactions and random noise. The final period deliberately shifts several feature distributions and outcome propensity. No external dataset or operational claim is made.

- Credit: synthetic 90-day delinquency, 450 days/45,000 generated events; 27,000 records in 90-day label-maturity embargo periods are excluded. Training days 0–107, calibration 198–215, threshold validation 306–323, holdout 414–449. Each prior partition's outcomes fully mature before the next begins.
- Fraud: same-day synthetic fraud, 180 days/18,000 events; train 0–107, calibration 108–125, threshold validation 126–143, holdout 144–179. Real fraud labels typically mature later; same-day truth here is exclusively a simulation assumption.
- For each task: 10,800 training, 1,800 calibration, 1,800 policy validation, 3,600 test observations. Explicit numeric pre-outcome feature allowlists exclude ID, event time, label timestamp and target. Duplicate IDs and temporal/maturity overlap fail closed. Standardization is fitted solely within training. Gradient boosting early stopping is disabled because its default random validation would compromise time order.
- Fit standardized logistic regression and histogram gradient boosting on train; calibrate each with held-out sigmoid mapping on calibration; select threshold maximizing recall under 20% policy-validation review budget (precision then threshold tie-breaks). Select champion by validation average precision only. Freeze both models, calibration and thresholds before testing. The held-out dataset is not reused for tuning or model choice.

## Results (independent synthetic test; seed 20261231)

| Task | Model | AP | Precision | Recall | Brier | Review fraction |
|---|---|---:|---:|---:|---:|---:|
| Credit | Logistic | 0.588 | 0.534 | 0.597 | 0.171 | 32.7% |
| Credit | Boosting (selected) | 0.613 | 0.534 | 0.597 | 0.169 | 32.7% |
| Fraud | Logistic (selected) | 0.545 | 0.388 | 0.690 | 0.117 | 31.4% |
| Fraud | Boosting | 0.534 | 0.398 | 0.682 | 0.116 | 30.3% |

AP is non-interpolated average precision; trapezoidal PR-AUC is separately reported. Credit test prevalence 29.3%; fraud test prevalence 17.6%; neither rate reflects actual markets. Compared with the validation budget of 20%, review rates exceed the limit on both held-out tasks: investigate shifts, staffing and documented policy rather than silently retuning on held-out data. Calibration may deteriorate under shift; raw versus calibrated Brier and occupied-bin calibration are displayed, not assumed to improve.

## Interpretation, monitoring and human control

The dashboard uses local one-feature reference substitution: replace a feature by the train median holding other features fixed, and measure change in calibrated probability. This is non-causal, not SHAP, not additive, and potentially unrealistic for correlated features. It is not an adverse action explanation. Examples are selected by deterministic position within review bands without using outcomes. Recommendations are only HUMAN_REVIEW and ROUTINE_MONITORING, no approval or refusal.

Population Stability Index (PSI) compares smoothed train-quantile bins to holdout; 0.20 is an illustrative alert threshold, not an industry rule. The generated credit debt-to-income shift flags investigation. Review rate overshoot is independently highlighted for both tasks. PSI alone cannot detect all concept drift or subgroup harms. Live monitoring would require independently validated outcome maturity, privacy controls and production governance which are outside this demo.

## Restrictions & release gates

The simulation is not intended to decide eligibility, lending terms, fraud guilt, account restrictions, payment processing or regulatory compliance. The banking stack has no import of the Python pipeline or experiment report other than the public synthetic data route, dashboard and test modules. No sensitive attributes, group identities, real performance or fairness validation are claimed. Production would require representative consented data, validated label definitions, legal review, subgroup analyses, out-of-time replication, independent model validation, security/privacy controls, operational human review processes and approved monitoring/rollback policies. See the existing banking production gates. The experiment does not override them.
