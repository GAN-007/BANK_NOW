import report from "./report.json";

/**
 * Independent, immutable experiment results. This module cannot accept customer data,
 * access the database, score new transactions, or mutate financial state.
 */
export const syntheticRiskReport = report;
export type RiskExperiment = typeof report.tasks.credit;
export type ExperimentMetrics = RiskExperiment["models"]["logistic_regression"]["test"];
export const riskTasks = [
  { key: "credit", experiment: report.tasks.credit },
  { key: "fraud", experiment: report.tasks.fraud },
] as const;
