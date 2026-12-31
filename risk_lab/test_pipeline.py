"""Tests for synthetic-only chronological modeling and reproducibility."""
import json
from pathlib import Path
import unittest
import numpy as np
from risk_lab.pipeline import (
    FEATURES, LABELS, LABEL_DELAY, WINDOWS, POLICY_BUDGET, artifact, build_experiment,
    check_leakage, chronological_split, metrics, psi, round_artifact, select_threshold, synthesize,
)


class PipelineTests(unittest.TestCase):
    def test_deterministic_unique_synthetic_generation(self):
        for task in FEATURES:
            left, right = synthesize(task,per_day=4), synthesize(task,per_day=4)
            self.assertTrue(left.equals(right))
            self.assertFalse(left.synthetic_id.duplicated().any())
            self.assertEqual(set(left.columns),set(FEATURES[task]) | {"synthetic_id","event_day","outcome_observed_day",LABELS[task]})
            self.assertTrue((left.outcome_observed_day==left.event_day+LABEL_DELAY[task]).all())

    def test_maturity_embargo_and_strict_features(self):
        for task in FEATURES:
            parts = chronological_split(task,synthesize(task,per_day=20))
            self.assertTrue(check_leakage(task,parts,FEATURES[task]))
            for name,(first,last) in WINDOWS[task].items():
                self.assertEqual((parts[name].event_day.min(),parts[name].event_day.max()),(first,last-1))
            for bad in ("event_day","outcome_observed_day","synthetic_id",LABELS[task]):
                with self.assertRaises(ValueError):
                    check_leakage(task,parts,FEATURES[task]+[bad])

    def test_cross_split_duplicate_and_maturity_rejected(self):
        parts=chronological_split("credit",synthesize("credit",per_day=20))
        parts["calibration"].iloc[0,parts["calibration"].columns.get_loc("synthetic_id")]=parts["train"].synthetic_id.iloc[0]
        with self.assertRaises(ValueError): check_leakage("credit",parts,FEATURES["credit"])
        parts=chronological_split("credit",synthesize("credit",per_day=20))
        parts["train"].loc[:,"outcome_observed_day"]+=100
        with self.assertRaises(ValueError): check_leakage("credit",parts,FEATURES["credit"])

    def test_threshold_capacity_never_uses_test(self):
        p=np.array([.1,.2,.3,.4,.5,.6,.7,.8,.9,1.0]); y=np.array([0,0,0,1,0,0,1,1,1,0])
        threshold=select_threshold(y,p,.2)
        self.assertLessEqual((p>=threshold).mean(),.2)
        self.assertEqual(threshold,.9)
        self.assertGreaterEqual(select_threshold(y,p,0),1)

    def test_metrics_and_psi(self):
        m=metrics(np.array([0,0,1,1]),np.array([.1,.2,.7,.8]),.5)
        self.assertEqual(m["confusion"],{"tn":2,"fp":0,"fn":0,"tp":2})
        self.assertEqual(m["average_precision"],1)
        self.assertAlmostEqual(m["brier_score"],.045)
        self.assertAlmostEqual(psi(np.arange(100),np.arange(100)),0)
        self.assertGreater(psi(np.arange(100),np.arange(100)+100),.2)

    def test_actual_training_artifact_reproducible(self):
        current=round_artifact(artifact())
        committed=json.loads((Path(__file__).resolve().parents[1]/"src/lib/risk-lab/report.json").read_text())
        self.assertEqual(current,committed)
        self.assertTrue(current["synthetic_only"])
        for task, t in current["tasks"].items():
            self.assertEqual(t["selected_model"],max(t["models"],key=lambda k:t["models"][k]["validation"]["average_precision"]))
            for model in t["models"].values():
                self.assertLessEqual(model["validation"]["review_rate"],POLICY_BUDGET)
                self.assertEqual(sum(model["test"]["confusion"].values()),3600)
                self.assertGreater(model["test"]["average_precision"],model["test"]["prevalence"])
            self.assertTrue(all(c["recommendation"] in {"HUMAN_REVIEW","ROUTINE_MONITORING"} and
                                all(e["feature"] in FEATURES[task] for e in c["explanation"]) for c in t["examples"]))
            self.assertTrue(t["recommendation_only"])


if __name__=="__main__":
    unittest.main()
