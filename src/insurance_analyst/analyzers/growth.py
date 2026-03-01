"""Growth trajectory and competitive opportunity analysis."""

from __future__ import annotations

from insurance_analyst.analyzers.base import AnalysisResult, BaseAnalyzer
from insurance_analyst.ingestion.parsers import cagr, pct_change, safe_divide, trend_direction
from insurance_analyst.models.company import InsuranceCompany
from insurance_analyst.models.enums import TrendDirection


class GrowthOpportunityAnalyzer(BaseAnalyzer):
    @property
    def name(self) -> str:
        return "Growth & Opportunity"

    def analyze(self, company: InsuranceCompany) -> AnalysisResult:
        periods = self._require_financials(company, min_years=2)
        metrics: dict = {}
        commentary: list[str] = []
        warnings: list[str] = []

        # ── Premium Growth ──
        npw_series = [fp.income_statement.net_premiums_written for fp in periods]
        npe_series = [fp.income_statement.net_premiums_earned for fp in periods]
        years = [fp.year for fp in periods]

        npw_cagr_val = cagr(npw_series[0], npw_series[-1], len(npw_series) - 1)
        metrics["npw_cagr"] = round(npw_cagr_val, 4) if npw_cagr_val else None

        yoy_growth_list = {}
        for i in range(1, len(npw_series)):
            g = pct_change(npw_series[i], npw_series[i - 1])
            yoy_growth_list[str(years[i])] = round(g, 4) if g is not None else None
        metrics["npw_yoy_growth"] = yoy_growth_list

        latest_yoy = pct_change(npw_series[-1], npw_series[-2]) if len(npw_series) >= 2 else None
        metrics["latest_npw_yoy"] = round(latest_yoy, 4) if latest_yoy is not None else None

        # Growth trend
        npw_trend = trend_direction(npw_series)
        metrics["npw_trend"] = npw_trend

        # ── Revenue Quality ──
        # Organic growth (net vs direct premium ratio trend)
        cession_ratios = []
        for fp in periods:
            cession = safe_divide(
                fp.income_statement.ceded_premiums,
                fp.income_statement.direct_premiums_written,
            )
            cession_ratios.append(cession)
        metrics["cession_ratio_history"] = {
            fp.period_label: round(c, 4) for fp, c in zip(periods, cession_ratios)
        }

        # Earned-to-written ratio (premium seasoning)
        etw = safe_divide(npe_series[-1], npw_series[-1])
        metrics["earned_to_written_ratio"] = round(etw, 4)

        # ── Policy Volume Growth ──
        years_available = company.years_available()
        if len(years_available) >= 2:
            first_yr = years_available[0]
            last_yr = years_available[-1]
            first_lobs = company.lob_for_year(first_yr)
            last_lobs = company.lob_for_year(last_yr)

            first_count = sum(l.policy_count or 0 for l in first_lobs)
            last_count = sum(l.policy_count or 0 for l in last_lobs)

            if first_count > 0:
                policy_growth = (last_count - first_count) / first_count
                metrics["policy_count_growth"] = round(policy_growth, 4)
                metrics["latest_policy_count"] = last_count
            else:
                metrics["policy_count_growth"] = None

        # ── Average Premium Trend ──
        avg_premium_series = []
        for yr in years_available:
            yr_lobs = company.lob_for_year(yr)
            total_npw = sum(l.net_premiums_written for l in yr_lobs)
            total_count = sum(l.policy_count or 0 for l in yr_lobs)
            if total_count > 0:
                avg_premium_series.append(total_npw / total_count * 1_000_000)  # Convert $M to per-policy
            else:
                avg_premium_series.append(None)

        valid_premiums = [p for p in avg_premium_series if p is not None]
        if len(valid_premiums) >= 2:
            metrics["avg_premium_trend"] = trend_direction(valid_premiums)
            metrics["avg_premium_latest"] = round(valid_premiums[-1], 2)

        # ── LOB Growth Mix ──
        lob_growth = {}
        if len(years_available) >= 2:
            first_lobs_map = {l.lob: l for l in company.lob_for_year(years_available[0])}
            last_lobs_map = {l.lob: l for l in company.lob_for_year(years_available[-1])}
            for lob_type, last_lob in last_lobs_map.items():
                first_lob = first_lobs_map.get(lob_type)
                if first_lob and first_lob.net_premiums_written > 0:
                    g = pct_change(last_lob.net_premiums_written, first_lob.net_premiums_written)
                    if g is not None:
                        lob_growth[lob_type.value] = round(g, 4)
        metrics["lob_growth_rates"] = lob_growth

        # Fastest / slowest growing lines
        if lob_growth:
            fastest = max(lob_growth.items(), key=lambda x: x[1])
            slowest = min(lob_growth.items(), key=lambda x: x[1])
            metrics["fastest_growing_lob"] = {"lob": fastest[0], "growth": fastest[1]}
            metrics["slowest_growing_lob"] = {"lob": slowest[0], "growth": slowest[1]}

        # ── Market Position Indicators ──
        latest_fp = periods[-1]
        surplus = latest_fp.balance_sheet.policyholder_surplus
        npw = latest_fp.income_statement.net_premiums_written

        # Capital deployment efficiency
        premium_to_surplus = safe_divide(npw, surplus)
        metrics["premium_to_surplus"] = round(premium_to_surplus, 2)

        # Book value and P/B if available
        if company.book_value_per_share is not None:
            metrics["book_value_per_share"] = company.book_value_per_share
        if company.price_to_book is not None:
            metrics["price_to_book"] = company.price_to_book

        # Net income growth
        ni_series = [fp.income_statement.net_income for fp in periods]
        ni_cagr = cagr(abs(ni_series[0]), abs(ni_series[-1]), len(ni_series) - 1) if ni_series[0] > 0 and ni_series[-1] > 0 else None
        metrics["net_income_cagr"] = round(ni_cagr, 4) if ni_cagr is not None else None

        # ── Scoring ──
        scores = []

        # Premium growth score
        if npw_cagr_val is not None:
            if npw_cagr_val >= 0.10:
                scores.append(90 * 0.30)
            elif npw_cagr_val >= 0.05:
                scores.append(75 * 0.30)
            elif npw_cagr_val >= 0.0:
                scores.append(50 * 0.30)
            elif npw_cagr_val >= -0.05:
                scores.append(30 * 0.30)
            else:
                scores.append(15 * 0.30)
        else:
            scores.append(50 * 0.30)

        # Growth consistency (all years positive?)
        positive_growth_years = sum(1 for g in yoy_growth_list.values() if g is not None and g > 0)
        consistency = positive_growth_years / len(yoy_growth_list) if yoy_growth_list else 0.5
        scores.append((30 + consistency * 60) * 0.15)

        # LOB diversification of growth
        if lob_growth:
            growing_lobs = sum(1 for g in lob_growth.values() if g > 0)
            growth_breadth = growing_lobs / len(lob_growth)
            scores.append((20 + growth_breadth * 70) * 0.15)
        else:
            scores.append(50 * 0.15)

        # Policy count growth
        pc_growth = metrics.get("policy_count_growth")
        if pc_growth is not None:
            if pc_growth >= 0.10:
                scores.append(85 * 0.15)
            elif pc_growth >= 0.03:
                scores.append(70 * 0.15)
            elif pc_growth >= 0:
                scores.append(50 * 0.15)
            else:
                scores.append(25 * 0.15)
        else:
            scores.append(50 * 0.15)

        # Valuation (P/B attractiveness)
        pb = company.price_to_book
        if pb is not None:
            if pb < 0.8:
                scores.append(85 * 0.15)  # Deep value
            elif pb < 1.2:
                scores.append(70 * 0.15)
            elif pb < 1.8:
                scores.append(50 * 0.15)
            else:
                scores.append(30 * 0.15)
        else:
            scores.append(50 * 0.15)

        # Earnings growth
        if ni_cagr is not None:
            if ni_cagr >= 0.12:
                scores.append(85 * 0.10)
            elif ni_cagr >= 0.05:
                scores.append(70 * 0.10)
            elif ni_cagr >= 0:
                scores.append(50 * 0.10)
            else:
                scores.append(20 * 0.10)
        else:
            scores.append(40 * 0.10)

        composite = sum(scores)

        # ── Trend ──
        trend_map = {
            "improving": TrendDirection.IMPROVING,
            "deteriorating": TrendDirection.DETERIORATING,
            "stable": TrendDirection.STABLE,
        }
        trend = trend_map[npw_trend]

        # ── Commentary ──
        if npw_cagr_val is not None:
            if npw_cagr_val >= 0.07:
                commentary.append(f"Strong premium growth at {npw_cagr_val:.1%} CAGR over the analysis period")
            elif npw_cagr_val >= 0.02:
                commentary.append(f"Moderate premium growth at {npw_cagr_val:.1%} CAGR")
            elif npw_cagr_val >= 0:
                commentary.append(f"Flat premiums with {npw_cagr_val:.1%} CAGR — limited organic growth")
            else:
                commentary.append(f"Declining premiums at {npw_cagr_val:.1%} CAGR — book is shrinking")
                warnings.append("SHRINKING BOOK: Net premiums written declining over the analysis period")

        if lob_growth:
            fastest = metrics.get("fastest_growing_lob", {})
            slowest = metrics.get("slowest_growing_lob", {})
            if fastest.get("growth", 0) > 0:
                commentary.append(
                    f"Fastest growing line: {fastest['lob']} at {fastest['growth']:.1%} total growth"
                )
            if slowest.get("growth", 0) < -0.05:
                commentary.append(
                    f"Shrinking line: {slowest['lob']} declining {slowest['growth']:.1%}"
                )

        if pb is not None:
            if pb < 0.8:
                commentary.append(f"Trading at {pb:.2f}x book — deep discount may signal opportunity or distress")
            elif pb < 1.2:
                commentary.append(f"Reasonable valuation at {pb:.2f}x book value")
            elif pb > 2.0:
                commentary.append(f"Premium valuation at {pb:.2f}x book — market pricing in strong growth")

        pc_growth = metrics.get("policy_count_growth")
        if pc_growth is not None:
            if pc_growth < -0.05:
                commentary.append(f"Policy count declining {pc_growth:.1%} — customer attrition concern")
                warnings.append("CUSTOMER LOSS: Total policy count declining across the portfolio")
            elif pc_growth > 0.05:
                commentary.append(f"Healthy policy count growth of {pc_growth:.1%}")

        return AnalysisResult(
            module_name=self.name,
            score=round(composite, 1),
            grade=AnalysisResult.score_to_grade(composite),
            trend=trend,
            metrics=metrics,
            commentary=commentary,
            warnings=warnings,
        )
