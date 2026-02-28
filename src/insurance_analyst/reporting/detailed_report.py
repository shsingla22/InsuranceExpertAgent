"""Detailed analysis report — full financial breakdown with all module outputs."""

from __future__ import annotations

from insurance_analyst.models.company import InsuranceCompany
from insurance_analyst.recommendation.engine import RecommendationResult
from insurance_analyst.recommendation.peer_comparison import PeerComparisonResult
from insurance_analyst.recommendation.scenario import ScenarioResult
from insurance_analyst.reporting.formatters import (
    format_currency,
    format_pct,
    format_ratio,
    format_score,
    trend_arrow,
)


class DetailedReport:
    """Generate comprehensive analysis report with all module details."""

    def generate(
        self,
        company: InsuranceCompany,
        result: RecommendationResult,
        scenario: ScenarioResult | None = None,
        peer: PeerComparisonResult | None = None,
    ) -> str:
        lines: list[str] = []

        lines.append("=" * 78)
        lines.append("  INSURANCE EXPERT ANALYST — DETAILED ANALYSIS REPORT")
        lines.append("=" * 78)
        lines.append(f"  {company.name} ({company.company_id})")
        lines.append(f"  Recommendation: {result.recommendation.value} | Score: {result.composite_score:.1f}/100")
        lines.append("=" * 78)
        lines.append("")

        # ── Section: Financial History ──
        lines.append(self._section_header("FINANCIAL HISTORY"))
        lines.extend(self._financial_history_table(company))
        lines.append("")

        # ── Section: Each Analysis Module ──
        for module_name, analysis in result.analysis_results.items():
            lines.append(self._section_header(module_name.upper()))
            lines.append(f"  Score: {format_score(analysis.score)}  |  Grade: {analysis.grade}  |  Trend: {trend_arrow(analysis.trend.value)} {analysis.trend.value.title()}")
            lines.append("")

            # Commentary
            if analysis.commentary:
                lines.append("  Analyst Commentary:")
                for c in analysis.commentary:
                    lines.append(f"    • {c}")
                lines.append("")

            # Warnings
            if analysis.warnings:
                lines.append("  ⚠ Warnings:")
                for w in analysis.warnings:
                    lines.append(f"    ⚠ {w}")
                lines.append("")

            # Key metrics
            lines.append("  Key Metrics:")
            lines.extend(self._format_metrics(analysis.metrics))
            lines.append("")

        # ── Section: Scenario Analysis ──
        if scenario:
            lines.append(self._section_header("SCENARIO ANALYSIS"))
            for case in [scenario.bull_case, scenario.base_case, scenario.bear_case]:
                lines.append(f"  {case.label} (Probability: {case.probability:.0%})")
                lines.append(f"    {case.narrative}")
                lines.append(f"    Combined Ratio: {format_pct(case.projected_combined_ratio)}")
                lines.append(f"    ROE:            {format_pct(case.projected_roe)}")
                lines.append(f"    Net Income:     {format_currency(case.projected_net_income)}")
                if case.projected_eps:
                    lines.append(f"    EPS:            ${case.projected_eps:.2f}")
                if case.projected_book_value_per_share:
                    lines.append(f"    BVPS:           ${case.projected_book_value_per_share:.2f}")
                if case.implied_price_range and case.implied_price_range[0]:
                    lines.append(f"    Price Range:    ${case.implied_price_range[0]:.2f} - ${case.implied_price_range[1]:.2f}")
                lines.append("")

            if scenario.expected_value_bvps:
                lines.append(f"  Expected BVPS (probability-weighted): ${scenario.expected_value_bvps:.2f}")
            lines.append("")

        # ── Section: Peer Comparison ──
        if peer:
            lines.append(self._section_header("PEER COMPARISON"))
            lines.append(f"  Ranking: #{peer.ranking} of {peer.total_peers}")
            lines.append(f"  Relative Score: {peer.relative_score:.1f}/100")
            lines.append("")
            lines.append(f"  {'Metric':<24} {'Company':>10} {'Peer Avg':>10} {'Peer Min':>10} {'Peer Max':>10} {'%ile':>6} {'vs Avg':>8}")
            lines.append("  " + "─" * 78)
            for m in peer.metrics:
                vs = "Better" if m.better_than_avg else "Worse"
                lines.append(
                    f"  {m.metric_name:<24} {m.company_value:>10.4f} {m.peer_average:>10.4f} "
                    f"{m.peer_min:>10.4f} {m.peer_max:>10.4f} {m.percentile_rank:>5.0f}% {vs:>8}"
                )
            lines.append("")

        # ── Section: All Warnings ──
        if result.all_warnings:
            lines.append(self._section_header("ALL WARNINGS & RED FLAGS"))
            for i, w in enumerate(result.all_warnings, 1):
                lines.append(f"  {i}. {w}")
            lines.append("")

        lines.append("=" * 78)
        lines.append("  End of Report — Insurance Expert Analyst v0.1.0")
        lines.append("=" * 78)

        return "\n".join(lines)

    def _section_header(self, title: str) -> str:
        return f"\n{'─' * 78}\n  {title}\n{'─' * 78}"

    def _financial_history_table(self, company: InsuranceCompany) -> list[str]:
        lines = []
        periods = [fp for fp in company.financials if fp.quarter is None]
        periods.sort(key=lambda fp: fp.year)

        if not periods:
            lines.append("  No annual financial data available.")
            return lines

        # Header
        year_headers = "".join(f"{fp.period_label:>12}" for fp in periods)
        lines.append(f"  {'Metric':<32}{year_headers}")
        lines.append("  " + "─" * (32 + 12 * len(periods)))

        # Rows
        rows = [
            ("Net Premiums Written", lambda fp: format_currency(fp.income_statement.net_premiums_written)),
            ("Net Premiums Earned", lambda fp: format_currency(fp.income_statement.net_premiums_earned)),
            ("Losses & LAE Incurred", lambda fp: format_currency(fp.income_statement.losses_and_lae_incurred)),
            ("Operating Expenses", lambda fp: format_currency(fp.income_statement.total_operating_expenses)),
            ("Underwriting Income", lambda fp: format_currency(fp.income_statement.underwriting_income)),
            ("Net Investment Income", lambda fp: format_currency(fp.income_statement.net_investment_income)),
            ("Net Income", lambda fp: format_currency(fp.income_statement.net_income)),
            ("Policyholder Surplus", lambda fp: format_currency(fp.balance_sheet.policyholder_surplus)),
            ("Total Invested Assets", lambda fp: format_currency(fp.balance_sheet.investments.total_invested_assets)),
            ("Loss Reserves", lambda fp: format_currency(fp.balance_sheet.loss_reserves)),
        ]

        for label, extractor in rows:
            values = "".join(f"{extractor(fp):>12}" for fp in periods)
            lines.append(f"  {label:<32}{values}")

        return lines

    def _format_metrics(self, metrics: dict, indent: int = 4) -> list[str]:
        lines = []
        prefix = " " * indent
        for key, value in metrics.items():
            if isinstance(value, dict):
                lines.append(f"{prefix}{key}:")
                for k2, v2 in value.items():
                    if isinstance(v2, float):
                        lines.append(f"{prefix}  {k2}: {v2:.4f}")
                    else:
                        lines.append(f"{prefix}  {k2}: {v2}")
            elif isinstance(value, list):
                lines.append(f"{prefix}{key}: [{len(value)} items]")
            elif isinstance(value, float):
                lines.append(f"{prefix}{key}: {value:.4f}")
            else:
                lines.append(f"{prefix}{key}: {value}")
        return lines
