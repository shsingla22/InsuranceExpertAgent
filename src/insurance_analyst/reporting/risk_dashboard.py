"""Risk dashboard — heat map view of all risk categories."""

from __future__ import annotations

from insurance_analyst.recommendation.engine import RecommendationResult
from insurance_analyst.reporting.formatters import trend_arrow


class RiskDashboard:
    """Generate a risk heat-map dashboard."""

    def generate(self, result: RecommendationResult) -> str:
        lines: list[str] = []

        risk_result = result.analysis_results.get("Risk Assessment")
        if not risk_result:
            return "  Risk assessment data not available."

        risk_scores = risk_result.metrics.get("risk_scores", {})
        if not risk_scores:
            return "  No risk scores computed."

        lines.append("=" * 78)
        lines.append("  RISK DASHBOARD")
        lines.append("=" * 78)
        lines.append(f"  {result.company_name} ({result.company_id})")
        lines.append("")

        # Composite risk score
        composite = risk_result.metrics.get("composite_risk_score", 0)
        overall_level = self._risk_level(composite)
        lines.append(f"  COMPOSITE RISK SCORE: {composite:.1f}/10  ({overall_level})")
        lines.append("")

        # Heat map
        lines.append("  " + "─" * 72)
        lines.append(f"  {'Risk Category':<22} {'Score':>6} {'Level':<14} {'Heat Map':<20} {'Detail'}")
        lines.append("  " + "─" * 72)

        for category, data in sorted(risk_scores.items(), key=lambda x: x[1]["score"], reverse=True):
            score = data["score"]
            level = self._risk_level(score)
            heat = self._heat_bar(score)
            detail = data.get("detail", "")
            cat_display = category.replace("_", " ").title()
            lines.append(f"  {cat_display:<22} {score:>5.0f}  {level:<14} {heat:<20} {detail}")

        lines.append("  " + "─" * 72)
        lines.append("")

        # Risk level legend
        lines.append("  RISK LEVEL LEGEND")
        lines.append("  " + "─" * 40)
        lines.append("  ████████░░  8-10  CRITICAL   — Immediate attention required")
        lines.append("  ██████░░░░  6-7   HIGH       — Significant concern")
        lines.append("  ████░░░░░░  4-5   ELEVATED   — Monitor closely")
        lines.append("  ██░░░░░░░░  2-3   LOW        — Well managed")
        lines.append("  █░░░░░░░░░  1     MINIMAL    — Negligible risk")
        lines.append("")

        # Top 3 risks
        top_risks = risk_result.metrics.get("top_3_risks", [])
        if top_risks:
            lines.append("  TOP RISK CONCERNS")
            lines.append("  " + "─" * 40)
            for i, risk in enumerate(top_risks, 1):
                lines.append(f"  {i}. [{risk['category'].replace('_', ' ').title()}] {risk['detail']}")
            lines.append("")

        # Stress test summary
        cap_result = result.analysis_results.get("Capital & Solvency")
        if cap_result:
            stress = cap_result.metrics.get("stress_tests", {})
            if stress:
                lines.append("  STRESS TEST RESULTS")
                lines.append("  " + "─" * 72)
                lines.append(f"  {'Scenario':<35} {'Impact':>12} {'Post-Stress':>14} {'RBC':>8} {'Status':>8}")
                lines.append("  " + "─" * 72)

                for name, data in stress.items():
                    impact = f"${data['surplus_impact']:,.0f}M"
                    post = f"${data['post_stress_surplus']:,.0f}M"
                    rbc = f"{data['post_stress_rbc']:.0f}%"
                    status = "PASS" if data["post_stress_rbc"] >= 200 else "FAIL"
                    scenario_name = name.replace("_", " ").title()
                    lines.append(f"  {scenario_name:<35} {impact:>12} {post:>14} {rbc:>8} {status:>8}")

                lines.append("")

        # Warnings
        if risk_result.warnings:
            lines.append("  ⚠ ACTIVE WARNINGS")
            lines.append("  " + "─" * 40)
            for w in risk_result.warnings:
                lines.append(f"  ⚠ {w}")
            lines.append("")

        lines.append("=" * 78)
        return "\n".join(lines)

    @staticmethod
    def _risk_level(score: float) -> str:
        if score >= 8:
            return "CRITICAL"
        elif score >= 6:
            return "HIGH"
        elif score >= 4:
            return "ELEVATED"
        elif score >= 2:
            return "LOW"
        return "MINIMAL"

    @staticmethod
    def _heat_bar(score: float) -> str:
        filled = int(score)
        empty = 10 - filled
        return "█" * filled + "░" * empty
