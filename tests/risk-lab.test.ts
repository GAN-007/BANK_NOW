import { describe, expect, it } from "vitest";
import { GET } from "@/app/api/risk-lab/route";
import { syntheticRiskReport, riskTasks } from "@/lib/risk-lab";

describe("public synthetic risk evidence", () => {
  it("serves only the committed synthetic artifact without inputs or mutation", async () => {
    const response = GET();
    expect(response.status).toBe(200);
    expect(response.headers.get("X-BANK-NOW-Data-Class")).toBe("SYNTHETIC-DEMONSTRATION");
    expect(await response.json()).toEqual(syntheticRiskReport);
    expect(syntheticRiskReport.synthetic_only).toBe(true);
  });
  it.each(riskTasks)("preserves chronology, maturity, capacity and holdout results ($key)", ({experiment}) => {
    const {train,calibration,validation_policy,test} = experiment.splits;
    expect(train.last_outcome_day).toBeLessThan(calibration.first_day);
    expect(calibration.last_outcome_day).toBeLessThan(validation_policy.first_day);
    expect(validation_policy.last_outcome_day).toBeLessThan(test.first_day);
    expect(experiment.leakage_checks_passed).toBe(true);
    expect(experiment.recommendation_only).toBe(true);
    for (const model of Object.values(experiment.models)) {
      expect(model.validation.review_rate).toBeLessThanOrEqual(syntheticRiskReport.validation_review_budget);
      expect(Object.values(model.test.confusion).reduce((a,b)=>a+b,0)).toBe(test.rows);
      expect(model.test.average_precision).toBeGreaterThan(model.test.prevalence);
    }
    expect(experiment.examples.every(c=>["HUMAN_REVIEW","ROUTINE_MONITORING"].includes(c.recommendation))).toBe(true);
  });
});
