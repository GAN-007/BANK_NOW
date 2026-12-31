import { syntheticRiskReport } from "@/lib/risk-lab";

export const dynamic = "force-static";

// Public synthetic fixture only; no request parameters, customer lookups or actions.
export function GET() {
  return Response.json(syntheticRiskReport, {
    headers: {
      "Cache-Control": "public, max-age=3600",
      "X-BANK-NOW-Data-Class": "SYNTHETIC-DEMONSTRATION",
    },
  });
}
