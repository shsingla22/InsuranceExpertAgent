"""Capital adequacy and solvency analysis — RBC, leverage, stress testing."""

from __future__ import annotations

from insurance_analyst.analyzers.base import AnalysisResult, BaseAnalyzer
from insurance_analyst.ingestion.parsers import safe_divide, score_metric, trend_direction
from insurance_analyst.models.company import InsuranceCompany
from insurance_analyst.models.enums import TrendDirection


class CapitalSolvencyAnalyzer(BaseAnalyzer):
    @property
    def name(self) -> str:
        return "Capital & Solvency"

    def analyze(self, company: InsuranceCompany) -> AnalysisResult:
        periods = self._require_financials(company, min_years=2)
        metrics: dict = {}
        commentary: list[str] = []
        warnings: list[str] = []

        latest = periods[-1]
        bs = latest.balance_sheet
        inc = latest.income_statement
        surplus = bs.policyholder_surplus

        # ── Core Leverage Ratios ──
        npw_to_surplus = safe_divide(inc.net_premiums_written, surplus)
        reserves_to_surplus = safe_divide(bs.loss_reserves, surplus)
        net_leverage = npw_to_surplus + reserves_to_surplus
        reinsurance_leverage = safe_divide(bs.reinsurance_recoverables, surplus)
        debt_to_surplus = safe_divide(bs.debt, surplus)
        kenney_ratio = safe_divide(surplus, inc.net_premiums_written)
        solvency_margin = safe_divide(surplus, inc.net_premiums_written)

        metrics["npw_to_surplus"] = round(npw_to_surplus, 2)
        metrics["reserves_to_surplus"] = round(reserves_to_surplus, 2)
        metrics["net_leverage_ratio"] = round(net_leverage, 2)
        metrics["reinsurance_leverage"] = round(reinsurance_leverage, 2)
        metrics["debt_to_surplus"] = round(debt_to_surplus, 2)
        metrics["kenney_ratio"] = round(kenney_ratio, 2)
        metrics["solvency_margin"] = round(solvency_margin, 2)

        # ── RBC Analysis ──
        rbc_history = {}
        rbc_values = []
        for fp in periods:
            if fp.statutory:
                rbc_history[fp.period_label] = fp.statutory.rbc_ratio
                rbc_values.append(fp.statutory.rbc_ratio)

        latest_rbc = rbc_values[-1] if rbc_values else None
        metrics["rbc_ratio_history"] = rbc_history
        metrics["latest_rbc_ratio"] = latest_rbc

        # ── Surplus Trend ──
        surplus_history = {
            fp.period_label: fp.balance_sheet.policyholder_surplus for fp in periods
        }
        surplus_values = [fp.balance_sheet.policyholder_surplus for fp in periods]
        metrics["surplus_history"] = surplus_history

        surplus_growth = safe_divide(
            surplus_values[-1] - surplus_values[0], abs(surplus_values[0])
        ) if len(surplus_values) >= 2 else 0
        metrics["surplus_total_growth"] = round(surplus_growth, 4)

        # ── Stress Testing (simplified) ──
        stress_results = self._run_stress_tests(latest, surplus)
        metrics["stress_tests"] = stress_results

        # ── Scoring ──
        # RBC score
        if latest_rbc is not None:
            rbc_score = score_metric(latest_rbc, {
                "excellent": 400, "good": 300, "adequate": 200, "poor": 150,
            }, higher_is_better=True)
        else:
            rbc_score = 50.0  # No data — neutral

        # Leverage score (lower is better)
        leverage_score = score_metric(net_leverage, {
            "excellent": 2.5, "good": 4.0, "adequate": 6.0, "poor": 8.0,
        }, higher_is_better=False)

        # Surplus growth score
        surplus_score = score_metric(surplus_growth, {
            "excellent": 0.20, "good": 0.10, "adequate": 0.0, "poor": -0.10,
        }, higher_is_better=True)

        # Debt leverage score
        debt_score = score_metric(debt_to_surplus, {
            "excellent": 0.10, "good": 0.20, "adequate": 0.35, "poor": 0.50,
        }, higher_is_better=False)

        composite = rbc_score * 0.35 + leverage_score * 0.25 + surplus_score * 0.25 + debt_score * 0.15

        # ── Trend ──
        if len(rbc_values) >= 2:
            rbc_trend_raw = trend_direction(rbc_values)
        else:
            rbc_trend_raw = trend_direction(surplus_values)
        trend_map = {
            "improving": TrendDirection.IMPROVING,
            "deteriorating": TrendDirection.DETERIORATING,
            "stable": TrendDirection.STABLE,
        }
        trend = trend_map[rbc_trend_raw]

        # ── Commentary ──
        if latest_rbc is not None:
            if latest_rbc >= 400:
                commentary.append(f"Very strong capitalization with {latest_rbc:.0f}% RBC ratio")
            elif latest_rbc >= 300:
                commentary.append(f"Strong capitalization with {latest_rbc:.0f}% RBC ratio")
            elif latest_rbc >= 200:
                commentary.append(f"Adequate capitalization with {latest_rbc:.0f}% RBC ratio")
            else:
                commentary.append(f"Weak capitalization — {latest_rbc:.0f}% RBC ratio approaching regulatory thresholds")
                warnings.append(f"LOW RBC: {latest_rbc:.0f}% ratio approaching Company Action Level (150%)")

        if net_leverage > 6.0:
            commentary.append(f"Highly leveraged at {net_leverage:.1f}x net leverage — limited loss absorption capacity")
            warnings.append(f"HIGH LEVERAGE: Net leverage ratio of {net_leverage:.1f}x exceeds conservative threshold")
        elif net_leverage < 3.0:
            commentary.append(f"Conservatively leveraged at {net_leverage:.1f}x net leverage")
        else:
            commentary.append(f"Moderate leverage at {net_leverage:.1f}x net leverage")

        if surplus_growth > 0.10:
            commentary.append(f"Surplus growing at {surplus_growth:.1%} over the analysis period — building capacity")
        elif surplus_growth < -0.05:
            commentary.append(f"Surplus declining {surplus_growth:.1%} — capital erosion underway")
            warnings.append("SURPLUS EROSION: Policyholder surplus declining over the analysis period")

        if debt_to_surplus > 0.35:
            warnings.append(f"ELEVATED DEBT: Debt-to-surplus of {debt_to_surplus:.1%} adds financial risk")

        if reinsurance_leverage > 0.5:
            commentary.append(f"Significant reinsurance dependency — recoverables at {reinsurance_leverage:.1%} of surplus")

        # Stress test commentary
        failed_tests = [t for t, r in stress_results.items() if r["post_stress_rbc"] < 200]
        if failed_tests:
            warnings.append(f"STRESS TEST: RBC falls below 200% in {len(failed_tests)} scenario(s): {', '.join(failed_tests)}")
        else:
            if stress_results:
                commentary.append("Passes all stress test scenarios with RBC above 200%")

        return AnalysisResult(
            module_name=self.name,
            score=round(composite, 1),
            grade=AnalysisResult.score_to_grade(composite),
            trend=trend,
            metrics=metrics,
            commentary=commentary,
            warnings=warnings,
        )

    def _run_stress_tests(self, period, surplus: float) -> dict:
        """Run simplified stress tests against current capital position."""
        results = {}
        rbc = period.statutory.rbc_ratio if period.statutory else 350.0
        bs = period.balance_sheet
        inv = bs.investments

        # Scenario 1: 1-in-100 catastrophe (25% of NPE as cat loss)
        cat_loss = period.income_statement.net_premiums_earned * 0.25
        post_cat_surplus = surplus - cat_loss
        post_cat_rbc = rbc * (post_cat_surplus / surplus) if surplus > 0 else 0
        results["catastrophe_1_in_100"] = {
            "scenario": "25% of NPE catastrophe loss",
            "surplus_impact": round(-cat_loss, 1),
            "post_stress_surplus": round(post_cat_surplus, 1),
            "post_stress_rbc": round(post_cat_rbc, 1),
        }

        # Scenario 2: 200bp interest rate increase
        # Assume bond portfolio loses duration × rate change in market value
        duration = inv.effective_duration or 4.0
        bond_loss = inv.total_bonds * duration * 0.02
        post_rate_surplus = surplus - bond_loss
        post_rate_rbc = rbc * (post_rate_surplus / surplus) if surplus > 0 else 0
        results["interest_rate_200bp"] = {
            "scenario": "200bp interest rate increase",
            "surplus_impact": round(-bond_loss, 1),
            "post_stress_surplus": round(post_rate_surplus, 1),
            "post_stress_rbc": round(post_rate_rbc, 1),
        }

        # Scenario 3: 30% equity market decline
        equity_loss = inv.total_equities * 0.30
        post_eq_surplus = surplus - equity_loss
        post_eq_rbc = rbc * (post_eq_surplus / surplus) if surplus > 0 else 0
        results["equity_decline_30pct"] = {
            "scenario": "30% equity market decline",
            "surplus_impact": round(-equity_loss, 1),
            "post_stress_surplus": round(post_eq_surplus, 1),
            "post_stress_rbc": round(post_eq_rbc, 1),
        }

        # Scenario 4: 10% adverse reserve development
        reserve_hit = bs.loss_reserves * 0.10
        post_res_surplus = surplus - reserve_hit
        post_res_rbc = rbc * (post_res_surplus / surplus) if surplus > 0 else 0
        results["adverse_reserve_10pct"] = {
            "scenario": "10% adverse reserve development",
            "surplus_impact": round(-reserve_hit, 1),
            "post_stress_surplus": round(post_res_surplus, 1),
            "post_stress_rbc": round(post_res_rbc, 1),
        }

        # Scenario 5: Combined (cat + equity stress)
        combined_loss = cat_loss + equity_loss
        post_comb_surplus = surplus - combined_loss
        post_comb_rbc = rbc * (post_comb_surplus / surplus) if surplus > 0 else 0
        results["combined_cat_equity"] = {
            "scenario": "Catastrophe + 30% equity decline",
            "surplus_impact": round(-combined_loss, 1),
            "post_stress_surplus": round(post_comb_surplus, 1),
            "post_stress_rbc": round(post_comb_rbc, 1),
        }

        return results
