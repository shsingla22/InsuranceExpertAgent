"""Profitability analysis — combined ratio decomposition, ROE, operating performance."""

from __future__ import annotations

from insurance_analyst.analyzers.base import AnalysisResult, BaseAnalyzer
from insurance_analyst.ingestion.parsers import (
    cagr,
    pct_change,
    safe_divide,
    score_metric,
    trend_direction,
)
from insurance_analyst.models.company import InsuranceCompany
from insurance_analyst.models.enums import TrendDirection


class ProfitabilityAnalyzer(BaseAnalyzer):
    @property
    def name(self) -> str:
        return "Profitability"

    def analyze(self, company: InsuranceCompany) -> AnalysisResult:
        periods = self._require_financials(company, min_years=2)
        metrics: dict = {}
        commentary: list[str] = []
        warnings: list[str] = []

        # ── Combined Ratio History ──
        combined_ratios = []
        loss_ratios = []
        expense_ratios = []
        roe_series = []
        operating_ratios = []

        for i, fp in enumerate(periods):
            inc = fp.income_statement
            bs = fp.balance_sheet
            npe = inc.net_premiums_earned
            npw = inc.net_premiums_written

            lr = safe_divide(inc.losses_and_lae_incurred, npe)
            er = safe_divide(inc.total_operating_expenses, npw)
            cr = lr + er
            combined_ratios.append(cr)
            loss_ratios.append(lr)
            expense_ratios.append(er)

            # Operating ratio = CR - (investment income / NPE)
            inv_benefit = safe_divide(inc.net_investment_income, npe)
            operating_ratios.append(cr - inv_benefit)

            # ROE
            if i > 0:
                prior_surplus = periods[i - 1].balance_sheet.policyholder_surplus
                avg_surplus = (prior_surplus + bs.policyholder_surplus) / 2
            else:
                avg_surplus = bs.policyholder_surplus
            roe = safe_divide(inc.net_income, avg_surplus)
            roe_series.append(roe)

        latest_cr = combined_ratios[-1]
        latest_lr = loss_ratios[-1]
        latest_er = expense_ratios[-1]
        latest_roe = roe_series[-1]
        latest_or = operating_ratios[-1]
        avg_cr = sum(combined_ratios) / len(combined_ratios)

        metrics["combined_ratio_history"] = {
            p.period_label: round(cr, 4) for p, cr in zip(periods, combined_ratios)
        }
        metrics["loss_ratio_history"] = {
            p.period_label: round(lr, 4) for p, lr in zip(periods, loss_ratios)
        }
        metrics["expense_ratio_history"] = {
            p.period_label: round(er, 4) for p, er in zip(periods, expense_ratios)
        }
        metrics["roe_history"] = {
            p.period_label: round(roe, 4) for p, roe in zip(periods, roe_series)
        }
        metrics["operating_ratio_history"] = {
            p.period_label: round(opr, 4) for p, opr in zip(periods, operating_ratios)
        }

        metrics["latest_combined_ratio"] = round(latest_cr, 4)
        metrics["latest_loss_ratio"] = round(latest_lr, 4)
        metrics["latest_expense_ratio"] = round(latest_er, 4)
        metrics["latest_roe"] = round(latest_roe, 4)
        metrics["latest_operating_ratio"] = round(latest_or, 4)
        metrics["avg_combined_ratio_5yr"] = round(avg_cr, 4)

        # Investment yield
        latest_fp = periods[-1]
        inv_yield = safe_divide(
            latest_fp.income_statement.net_investment_income,
            latest_fp.balance_sheet.investments.total_invested_assets,
        )
        metrics["investment_yield"] = round(inv_yield, 4)

        # Underwriting leverage
        uw_leverage = safe_divide(
            latest_fp.income_statement.net_premiums_written,
            latest_fp.balance_sheet.policyholder_surplus,
        )
        metrics["underwriting_leverage"] = round(uw_leverage, 2)

        # Premium growth
        if len(periods) >= 2:
            first_npw = periods[0].income_statement.net_premiums_written
            last_npw = periods[-1].income_statement.net_premiums_written
            npw_cagr = cagr(first_npw, last_npw, len(periods) - 1)
            metrics["npw_cagr"] = round(npw_cagr, 4) if npw_cagr is not None else None

            yoy_growth = pct_change(last_npw, periods[-2].income_statement.net_premiums_written)
            metrics["npw_yoy_growth"] = round(yoy_growth, 4) if yoy_growth is not None else None

        # ── Scoring ──
        # Score each component and compute weighted average
        cr_score = score_metric(latest_cr, {
            "excellent": 0.90, "good": 0.95, "adequate": 1.00, "poor": 1.05,
        }, higher_is_better=False)

        roe_score = score_metric(latest_roe, {
            "excellent": 0.15, "good": 0.10, "adequate": 0.06, "poor": 0.02,
        }, higher_is_better=True)

        or_score = score_metric(latest_or, {
            "excellent": 0.85, "good": 0.90, "adequate": 0.95, "poor": 1.00,
        }, higher_is_better=False)

        yield_score = score_metric(inv_yield, {
            "excellent": 0.045, "good": 0.035, "adequate": 0.025, "poor": 0.015,
        }, higher_is_better=True)

        composite = cr_score * 0.35 + roe_score * 0.30 + or_score * 0.20 + yield_score * 0.15

        # ── Trend ──
        # For CR, lower is better, so negate for trend detection
        cr_trend_raw = trend_direction([-c for c in combined_ratios])
        trend_map = {
            "improving": TrendDirection.IMPROVING,
            "deteriorating": TrendDirection.DETERIORATING,
            "stable": TrendDirection.STABLE,
        }
        trend = trend_map[cr_trend_raw]

        # ── Commentary ──
        if latest_cr < 0.92:
            commentary.append(f"Outstanding underwriting discipline with {latest_cr:.1%} combined ratio")
        elif latest_cr < 1.00:
            commentary.append(f"Profitable underwriting at {latest_cr:.1%} combined ratio")
        else:
            commentary.append(f"Underwriting loss with {latest_cr:.1%} combined ratio — reliant on investment income")

        if latest_roe > 0.12:
            commentary.append(f"Strong return on equity of {latest_roe:.1%}")
        elif latest_roe > 0.06:
            commentary.append(f"Adequate return on equity of {latest_roe:.1%}")
        elif latest_roe > 0:
            commentary.append(f"Below-target ROE of {latest_roe:.1%} — capital not working efficiently")
        else:
            commentary.append(f"Negative ROE of {latest_roe:.1%} — destroying shareholder value")
            warnings.append("NEGATIVE ROE: Company is losing money on a sustained basis")

        if trend == TrendDirection.IMPROVING:
            commentary.append("Combined ratio trend is improving — underwriting discipline tightening")
        elif trend == TrendDirection.DETERIORATING:
            commentary.append("Combined ratio trend is deteriorating — loss or expense creep detected")
            warnings.append("DETERIORATING PROFITABILITY: Combined ratio worsening over analysis period")

        if latest_cr > 1.10:
            warnings.append(f"CRITICAL: Combined ratio of {latest_cr:.1%} indicates severe underwriting losses")

        # Expense efficiency observation
        if latest_er > 0.34:
            commentary.append(f"High expense ratio of {latest_er:.1%} — operational efficiency concerns")
            warnings.append("HIGH EXPENSES: Expense ratio significantly above industry average")
        elif latest_er < 0.26:
            commentary.append(f"Best-in-class expense ratio of {latest_er:.1%}")

        return AnalysisResult(
            module_name=self.name,
            score=round(composite, 1),
            grade=AnalysisResult.score_to_grade(composite),
            trend=trend,
            metrics=metrics,
            commentary=commentary,
            warnings=warnings,
        )
