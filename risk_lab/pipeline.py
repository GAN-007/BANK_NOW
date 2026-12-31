"""Independent synthetic risk experiment. No banking APIs, databases or secrets."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
import sklearn
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    average_precision_score, precision_recall_curve, auc, roc_auc_score,
    brier_score_loss, log_loss, confusion_matrix,
)
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from threadpoolctl import threadpool_limits

SEED = 20261231
TASK_DAYS = {"credit":450, "fraud":180}
LABEL_DELAY = {"credit":90, "fraud":0}
WINDOWS = {
    "credit":{"train":(0,108),"calibration":(198,216),"validation_policy":(306,324),"test":(414,450)},
    "fraud":{"train":(0,108),"calibration":(108,126),"validation_policy":(126,144),"test":(144,180)},
}
PER_DAY = 100
POLICY_BUDGET = 0.20
DRIFT_ALERT = 0.20
FEATURES = {
    "credit": ["debt_to_income", "income_volatility", "utilization", "prior_late_ratio", "cash_buffer_months", "requested_ratio"],
    "fraud": ["amount_deviation", "recent_attempts", "device_new", "distance_bucket", "merchant_novelty", "hour_rarity"],
}
LABELS = {"credit": "synthetic_90d_delinquency", "fraud": "synthetic_fraud_event"}
TASK_NAMES = {"credit": "90-day delinquency risk", "fraud": "Transaction fraud risk"}
MODEL_NAMES = ("logistic_regression", "gradient_boosting")


def sigmoid(x):
    return 1 / (1 + np.exp(-np.clip(x, -36, 36)))


def synthesize(task, seed=SEED, per_day=PER_DAY):
    """Draw all permitted features before drawing a stochastic simulated outcome."""
    if task not in FEATURES or per_day <= 0:
        raise ValueError("unknown task or invalid volume")
    rng = np.random.default_rng(seed + (1 if task == "fraud" else 0))
    days = np.repeat(np.arange(TASK_DAYS[task]), per_day)
    n = len(days)
    late = (days >= WINDOWS[task]["test"][0]).astype(float)
    if task == "credit":
        dti = np.clip(rng.beta(2.4, 4.0, n) + .09 * late, 0, 1.2)
        vol = rng.beta(2, 5, n)
        util = rng.beta(2.5, 3.2, n)
        late_ratio = rng.beta(1.1, 9, n)
        buffer = np.clip(rng.gamma(2, 1.3, n) - .35 * late, 0, 12)
        ratio = rng.beta(2.2, 4, n)
        x = np.column_stack([dti, vol, util, late_ratio, buffer, ratio])
        latent = (-4.6 + 3.6*dti + 1.5*vol + 1.45*util + 4.5*late_ratio
                  - .37*buffer + 1.3*ratio + 2.0*((dti>.55)&(util>.65))
                  + .45*late + rng.normal(0,.5,n))
    else:
        amount = np.clip(rng.lognormal(-.05, .66, n) * (1+.23*late), 0, 12)
        attempts = rng.poisson(1.4 + .65*late, n)
        device = rng.binomial(1, .12+.06*late, n)
        distance = rng.integers(0, 5, n)
        merchant = rng.beta(1.6, 4.5, n)
        hour = rng.beta(1.5, 4, n)
        x = np.column_stack([amount, attempts, device, distance, merchant, hour])
        latent = (-5.6 + .76*amount + .23*attempts + .9*device + .27*distance
                  + 1.4*merchant + 1.2*hour + 1.7*((device==1)&(amount>1.3))
                  + .42*late + rng.normal(0,.55,n))
    data = pd.DataFrame(x, columns=FEATURES[task])
    data.insert(0, "event_day", days)
    data.insert(1, "outcome_observed_day", days + LABEL_DELAY[task])
    data.insert(0, "synthetic_id", [f"{task[:1].upper()}-{i:06}" for i in range(n)])
    data[LABELS[task]] = rng.binomial(1, sigmoid(latent))
    return data


def chronological_split(task,data):
    """Credit windows observe a 90-day maturity embargo; fraud outcomes arrive on event day."""
    if data.synthetic_id.duplicated().any() or not data.event_day.is_monotonic_increasing:
        raise ValueError("duplicate IDs or unordered event time")
    return {name: data[(data.event_day>=start)&(data.event_day<end)].copy()
            for name, (start,end) in WINDOWS[task].items()}


def check_leakage(task, parts, selected_features):
    if list(selected_features) != FEATURES[task]:
        raise ValueError("strict point-in-time feature allowlist violated")
    previous_end = -1
    previous_outcome_end = -1
    seen = set()
    for part in parts.values():
        if part.empty or part.event_day.min() <= previous_end or part.event_day.min() <= previous_outcome_end or part.synthetic_id.duplicated().any():
            raise ValueError("overlapping/nonchronological split or duplicate IDs")
        if seen.intersection(part.synthetic_id):
            raise ValueError("cross-split duplicate IDs")
        if not np.isfinite(part[selected_features].to_numpy()).all():
            raise ValueError("non-finite model inputs")
        if part[LABELS[task]].nunique() != 2:
            raise ValueError("each chronological partition must contain both outcomes")
        if not (part.outcome_observed_day == part.event_day + LABEL_DELAY[task]).all():
            raise ValueError("outcome maturity timestamps inconsistent")
        previous_end = part.event_day.max()
        previous_outcome_end = part.outcome_observed_day.max()
        seen.update(part.synthetic_id)
    return True


def logits(p):
    p = np.clip(p, 1e-7, 1-1e-7)
    return np.log(p/(1-p)).reshape(-1, 1)


def calibrate(model, x, y):
    # Calibration labels are never reused for fitting base model or choosing policy.
    calibrator = LogisticRegression(C=1000, max_iter=1000, random_state=SEED)
    calibrator.fit(logits(model.predict_proba(x)[:,1]), y)
    return calibrator


def score(model, calibrator, x):
    return calibrator.predict_proba(logits(model.predict_proba(x)[:,1]))[:,1]


def select_threshold(y, probabilities, budget=POLICY_BUDGET):
    """Select policy solely on validation-policy data, constrained to review capacity."""
    best = (0.0, 0.0, float(np.nextafter(1.0, 2.0)))
    positives = max(1, int(sum(y)))
    for threshold in np.unique(np.r_[1.0, probabilities])[::-1]:
        review = probabilities >= threshold
        if review.mean() > budget:
            continue
        tp = sum(np.asarray(y)[review])
        candidate = (float(tp / positives), float(tp / max(1, review.sum())), float(threshold))
        if candidate > best:
            best = candidate
    return best[2]


def calibration_bins(y, p, count=10):
    y, p = np.asarray(y), np.asarray(p)
    ids = np.minimum((p * count).astype(int), count-1)
    return [{"bin": i, "count": int(sum(ids==i)), "mean_probability": float(p[ids==i].mean()),
             "observed_rate": float(y[ids==i].mean())} for i in range(count) if (ids==i).any()]


def metrics(y, p, threshold):
    y, p = np.asarray(y), np.asarray(p)
    tn,fp,fn,tp = map(int, confusion_matrix(y, p>=threshold, labels=[0,1]).ravel())
    bins = calibration_bins(y,p)
    prec, rec, _ = precision_recall_curve(y,p)
    return {
        "n": int(len(y)), "prevalence": float(y.mean()),
        "average_precision": float(average_precision_score(y,p)),
        "pr_auc_trapezoidal": float(auc(rec,prec)),
        "roc_auc": float(roc_auc_score(y,p)),
        "precision": tp/max(1,tp+fp), "recall": tp/max(1,tp+fn),
        "review_rate": (tp+fp)/len(y), "brier_score": float(brier_score_loss(y,p)),
        "log_loss": float(log_loss(y,p)), "threshold": float(threshold),
        "ece": sum(b["count"]*abs(b["mean_probability"]-b["observed_rate"]) for b in bins)/len(y),
        "confusion": {"tn":tn,"fp":fp,"fn":fn,"tp":tp},
        "calibration_bins": bins,
    }


def psi(reference, current):
    """Reference quantile bins with infinite edge coverage and small count smoothing."""
    reference, current = np.asarray(reference), np.asarray(current)
    edges = np.unique(np.quantile(reference, np.linspace(0,1,11))[1:-1])
    edges = np.r_[-np.inf, edges, np.inf]
    a, b = np.histogram(reference, edges)[0]+0.5, np.histogram(current, edges)[0]+0.5
    a, b = a/a.sum(), b/b.sum()
    return float(np.sum((b-a)*np.log(b/a)))


def explain(model, calibrator, row, baseline):
    """Local one-feature reference substitution, not a causal attribution or SHAP."""
    original = float(score(model,calibrator,row)[0])
    effects = []
    for feature in row.columns:
        modified = row.copy()
        modified[feature] = baseline[feature]
        delta = original - float(score(model,calibrator,modified)[0])
        effects.append({"feature":feature, "value":float(row.iloc[0][feature]),
                        "train_reference":float(baseline[feature]),"score_change":delta})
    return sorted(effects,key=lambda v:abs(v["score_change"]),reverse=True)


def build_experiment(task, per_day=PER_DAY):
    data = synthesize(task, per_day=per_day)
    features, label = FEATURES[task], LABELS[task]
    parts = chronological_split(task,data)
    check_leakage(task, parts, features)
    tr, cal, val, test = (parts[k] for k in ("train","calibration","validation_policy","test"))
    models = {
       "logistic_regression": make_pipeline(StandardScaler(), LogisticRegression(max_iter=1000,random_state=SEED)),
       "gradient_boosting": HistGradientBoostingClassifier(max_iter=100,learning_rate=.075,max_leaf_nodes=15,
                              min_samples_leaf=45,l2_regularization=1.0,random_state=SEED,early_stopping=False),
    }
    results, fitted = {}, {}
    for name, model in models.items():
        model.fit(tr[features],tr[label])
        calibration = calibrate(model,cal[features],cal[label])
        vp = score(model,calibration,val[features])
        threshold = select_threshold(val[label],vp)
        results[name] = {"validation":metrics(val[label],vp,threshold),
                         "calibration_fit_examples":int(len(cal)),
                         "calibration_method":"sigmoid via held-out logistic mapping",
                         "model_parameters": ({"C":1.0,"standardized":True} if name=="logistic_regression" else
                              {"max_iter":100,"learning_rate":.075,"max_leaf_nodes":15,"min_samples_leaf":45,
                               "l2_regularization":1.0,"early_stopping":False})}
        fitted[name] = (model,calibration,threshold)
    champion = max(MODEL_NAMES,key=lambda name:results[name]["validation"]["average_precision"])
    for name,(model,calibration,threshold) in fitted.items():
        raw = model.predict_proba(test[features])[:,1]
        calibrated = score(model,calibration,test[features])
        results[name]["test"] = metrics(test[label],calibrated,threshold)
        results[name]["uncalibrated_test_brier"] = float(brier_score_loss(test[label],raw))
        results[name]["calibrator_parameters"] = {"intercept":float(calibration.intercept_[0]),
                                                  "coefficient":float(calibration.coef_[0,0])}
    model, calibration, threshold = fitted[champion]
    holdout_scores = score(model,calibration,test[features])
    baseline = tr[features].median()
    drift = [{"feature": f,"psi":psi(tr[f],test[f])} for f in features]
    drift.append({"feature":"model_probability","psi":psi(score(model,calibration,tr[features]),holdout_scores)})
    for item in drift:
        item["status"] = "investigate" if item["psi"]>=DRIFT_ALERT else "within_demo_threshold"
    examples = []
    review_indices = np.flatnonzero(holdout_scores>=threshold)
    routine_indices = np.flatnonzero(holdout_scores<threshold)
    # Deterministic spread of cases, selected by index and policy, not outcome.
    for pool in (review_indices,routine_indices):
        for idx in pool[np.linspace(0,len(pool)-1,min(3,len(pool)),dtype=int)] if len(pool) else []:
            row = test.iloc[[int(idx)]]
            examples.append({"id":str(row.synthetic_id.iloc[0]),"event_day":int(row.event_day.iloc[0]),
                             "score":float(holdout_scores[idx]),"recommendation":
                             "HUMAN_REVIEW" if holdout_scores[idx]>=threshold else "ROUTINE_MONITORING",
                             "explanation":explain(model,calibration,row[features],baseline)[:3]})
    split = {name:{"first_day":int(frame.event_day.min()),"last_day":int(frame.event_day.max()),
                   "rows":len(frame),"positives":int(frame[label].sum()),"last_outcome_day":int(frame.outcome_observed_day.max())} for name,frame in parts.items()}
    return {"title":TASK_NAMES[task],"outcome":label,"feature_allowlist":features,
            "dataset_sha256":hashlib.sha256(data.to_csv(index=False,float_format="%.12g",lineterminator="\n").encode()).hexdigest(),
            "splits":split,"generated_events":len(data),"unused_embargo_events":len(data)-sum(len(p) for p in parts.values()),"label_delay_days":LABEL_DELAY[task],"leakage_checks_passed":True,"models":results,"selected_model":champion,
            "selection_basis":"validation-policy average precision only; holdout never used for selection or calibration",
            "drift":drift,"drift_alert_threshold":DRIFT_ALERT,"examples":examples,
            "recommendation_only":True}


def artifact(per_day=PER_DAY):
    with threadpool_limits(limits=1):
        return {"schema_version":1,"synthetic_only":True,"seed":SEED,"events_per_day_per_task":per_day,
                "days_per_task":TASK_DAYS,"validation_review_budget":POLICY_BUDGET,"runtime":
                    {"numpy":np.__version__,"pandas":pd.__version__,"scikit_learn":sklearn.__version__},
                "tasks":{task:build_experiment(task,per_day) for task in FEATURES}}


def round_artifact(value):
    if isinstance(value,float): return round(value,10)
    if isinstance(value,dict): return {k:round_artifact(v) for k,v in value.items()}
    if isinstance(value,list): return [round_artifact(v) for v in value]
    return value


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out",type=Path,default=Path(__file__).resolve().parents[1]/"src/lib/risk-lab/report.json")
    parser.add_argument("--verify",action="store_true",help="retrain and compare exact checked-in experiment")
    options = parser.parse_args()
    result = json.dumps(round_artifact(artifact()),indent=2,sort_keys=True,allow_nan=False)+"\n"
    if options.verify:
        if options.out.read_text()!=result:
            raise SystemExit("Experiment artifact differs; regenerate in pinned environment and investigate")
        print("PASS: retrained artifact exactly matches committed report")
    else:
        options.out.parent.mkdir(parents=True,exist_ok=True)
        options.out.write_text(result)
        print(f"Saved synthetic-only report to {options.out}")
    for task, payload in json.loads(result)["tasks"].items():
        print(task, payload["selected_model"], "held-out AP:",
              {k:round(v["test"]["average_precision"],4) for k,v in payload["models"].items()})

if __name__ == "__main__":
    main()
