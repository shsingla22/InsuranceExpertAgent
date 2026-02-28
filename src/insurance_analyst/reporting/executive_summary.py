"""Executive summary report — one-page analyst view."""

from __future__ import annotations

from insurance_analyst.models.company import InsuranceCompany
from insurance_analyst.recommendation.engine import RecommendationResult
from insurance_analyst.recommendation.scenario import ScenarioAnalyzer, ScenarioResult
from insurance_analyst.reporting.formatters import (
    format_currency,
    format_pct,
    format_score,
    rating_color_label,
    trend_arrow,
)


class ExecutiveSummaryReport:
    """Generate a concise executive summary for an insurance company analysis."""

    def generate(
        self,
        company: InsuranceCompany,
        result: RecommendationResult,
        scenario: ScenarioResult | None = None,
    ) -> str:
        """Return formatted executive summary as text."""
        lines: list[str] = []

        # ── Header ──
        lines.append("=" * 78)
        lines.append(f"  INSURANCE ANALYST — EXECUTIVE SUMMARY")
        lines.append("=" * 78)
        lines.append("")

        # ── Company Profile ──
        lines.append(f"  Company:        {company.name}")
        lines.append(f"  Ticker/ID:      {company.company_id}")
        if company.domicile_state:
            lines.append(f"  Domicile:       {company.domicile_state}, {company.country}")
        lines.append(f"  Type:           {company.company_type.value.title()}")
        if company.am_best_rating:
            lines.append(f"  AM Best:        {company.am_best_rating.value}")
        if company.sp_rating:
            lines.append(f"  S&P:            {company.sp_rating.value}")
        if company.market_cap_millions:
            lines.append(f"  Market Cap:     {format_currency(company.market_cap_millions)}")
        if company.current_stock_price:
            lines.append(f"  Stock Price:    ${company.current_stock_price:.2f}")
        if company.price_to_book:
            lines.append(f"  Price/Book:     {company.price_to_book:.2f}x")
        lines.append("")

        # ── Recommendation Box ──
        rec_label = rating_color_label(result.recommendation.value)
        lines.append("┌" + "─" * 76 + "┐")
        lines.append(f"│  RECOMMENDATION: {rec_label:<57}│")
        lines.append(f"│  Composite Score: {format_score(result.composite_score):<55}│")
        lines.append(f"│  Conviction:      {result.conviction.value.upper():<55}│")
        lines.append(f"│  Overall Trend:   {trend_arrow(result.overall_trend.value)} {result.overall_trend.value.title():<51}│")
        lines.append("└" + "─" * 76 + "┘")
        lines.append("")

        # ── Key Thesis ──
        lines.append("  KEY THESIS")
        lines.append("  " + "─" * 40)
        for i, thesis in enumerate(result.key_thesis, 1):
            lines.append(f"  {i}. {thesis}")
        lines.append("")

        # ── Pillar Scores ──
        lines.append("  ANALYSIS PILLARS")
        lines.append("  " + "─" * 72)
        lines.append(f"  {'Pillar':<28} {'Score':>6}  {'Grade':>5}  {'Trend':>8}  {'Weight':>6}")
        lines.append("  " + "─" * 72)
        for pillar_name, weight in result.pillar_weights.items():
            score = result.pillar_scores.get(pillar_name, 0)
            grade = result.pillar_grades.get(pillar_name, "-")
            trend = result.pillar_trends.get(pillar_name, "stable")
            arrow = trend_arrow(trend)
            lines.append(
                f"  {pillar_name:<28} {score:>5.1f}  {grade:>5}  {arrow} {trend:<5}  {weight:>5.0%}"
            )
        lines.append("  " + "─" * 72)
        lines.append(f"  {'COMPOSITE':<28} {result.composite_score:>5.1f}  {result.grade:>5}")
        lines.append("")

        # ── Top Risks ──
        if result.top_risks:
            lines.append("  TOP RISKS")
            lines.append("  " + "─" * 40)
            for risk in result.top_risks:
                lines.append(f"  ⚠ {risk}")
            lines.append("")

        # ── Top Catalysts ──
        if result.top_catalysts:
            lines.append("  POSITIVE CATALYSTS")
            lines.append("  " + "─" * 40)
            for cat in result.top_catalysts:
                lines.append(f"  ✦ {cat}")
            lines.append("")

        # ── Scenario Summary ──
        if scenario:
            lines.append("  SCENARIO ANALYSIS (Next 12 Months)")
            lines.append("  " + "─" * 72)
            lines.append(f"  {'Scenario':<14} {'Prob':>5}  {'CR':>8}  {'ROE':>8}  {'EPS':>8}  {'BVPS':>8}  {'Price Range':>14}")
            lines.append("  " + "─" * 72)

            for case in [scenario.bull_case, scenario.base_case, scenario.bear_case]:
                eps_str = f"${case.projected_eps:.2f}" if case.projected_eps else "N/A"
                bvps_str = f"${case.projected_book_value_per_share:.2f}" if case.projected_book_value_per_share else "N/A"
                if case.implied_price_range and case.implied_price_range[0] is not None:
                    price_str = f"${case.implied_price_range[0]:.0f}-${case.implied_price_range[1]:.0f}"
                else:
                    price_str = "N/A"
                lines.append(
                    f"  {case.label:<14} {case.probability:>4.0%}  "
                    f"{format_pct(case.projected_combined_ratio):>8}  "
                    f"{format_pct(case.projected_roe):>8}  "
                    f"{eps_str:>8}  {bvps_str:>8}  {price_str:>14}"
                )

            if scenario.expected_value_bvps:
                lines.append("")
                lines.append(f"  Expected Book Value (probability-weighted): ${scenario.expected_value_bvps:.2f}")
            lines.append("")

        # ── Key Financial Highlights ──
        prof = result.analysis_results.get("Profitability")
        if prof:
            lines.append("  KEY FINANCIAL METRICS")
            lines.append("  " + "─" * 40)
            m = prof.metrics
            lines.append(f"  Combined Ratio:     {format_pct(m.get('latest_combined_ratio'))}")
            lines.append(f"  Loss Ratio:         {format_pct(m.get('latest_loss_ratio'))}")
            lines.append(f"  Expense Ratio:      {format_pct(m.get('latest_expense_ratio'))}")
            lines.append(f"  Operating Ratio:    {format_pct(m.get('latest_operating_ratio'))}")
            lines.append(f"  Return on Equity:   {format_pct(m.get('latest_roe'))}")
            lines.append(f"  Investment Yield:   {format_pct(m.get('investment_yield'))}")
            if m.get("npw_cagr") is not None:
                lines.append(f"  Premium CAGR:       {format_pct(m.get('npw_cagr'))}")

        cap = result.analysis_results.get("Capital & Solvency")
        if cap:
            cm = cap.metrics
            if cm.get("latest_rbc_ratio"):
                lines.append(f"  RBC Ratio:          {cm['latest_rbc_ratio']:.0f}%")
            lines.append(f"  Net Leverage:       {cm.get('net_leverage_ratio', 'N/A')}x")

        lines.append("")
        lines.append("=" * 78)
        lines.append("  Generated by Insurance Expert Analyst v0.1.0")
        lines.append("=" * 78)

        return "\n".join(lines)
