"""Investment portfolio analysis — asset allocation, ALM, credit quality, yield."""

from __future__ import annotations

from insurance_analyst.analyzers.base import AnalysisResult, BaseAnalyzer
from insurance_analyst.ingestion.parsers import safe_divide, score_metric, trend_direction
from insurance_analyst.models.company import InsuranceCompany
from insurance_analyst.models.enums import TrendDirection


class InvestmentAnalyzer(BaseAnalyzer):
    @property
    def name(self) -> str:
        return "Investment Portfolio"

    def analyze(self, company: InsuranceCompany) -> AnalysisResult:
        periods = self._require_financials(company, min_years=2)
        metrics: dict = {}
        commentary: list[str] = []
        warnings: list[str] = []

        latest = periods[-1]
        inv = latest.balance_sheet.investments
        total = inv.total_invested_assets

        # ── Asset Allocation ──
        bond_pct = safe_divide(inv.total_bonds, total)
        equity_pct = safe_divide(inv.total_equities, total)
        alt_pct = safe_divide(inv.alternative_investments, total)
        cash_pct = safe_divide(inv.cash_and_equivalents, total)
        mortgage_pct = safe_divide(inv.mortgage_loans, total)

        metrics["asset_allocation"] = {
            "bonds_pct": round(bond_pct, 4),
            "equities_pct": round(equity_pct, 4),
            "alternatives_pct": round(alt_pct, 4),
            "mortgages_pct": round(mortgage_pct, 4),
            "cash_pct": round(cash_pct, 4),
        }
        metrics["total_invested_assets"] = total

        # ── Fixed Income Detail ──
        if inv.total_bonds > 0:
            govt_pct = safe_divide(inv.us_government_bonds + inv.state_municipal_bonds, inv.total_bonds)
            corp_pct = safe_divide(inv.corporate_bonds, inv.total_bonds)
            mbs_pct = safe_divide(inv.mortgage_backed_securities, inv.total_bonds)

            metrics["bond_composition"] = {
                "government_municipal_pct": round(govt_pct, 4),
                "corporate_pct": round(corp_pct, 4),
                "mbs_pct": round(mbs_pct, 4),
            }

        # ── Duration & ALM ──
        metrics["effective_duration"] = inv.effective_duration
        metrics["average_credit_quality"] = inv.average_credit_quality

        # Estimate liability duration (insurance reserves are ~3-4 years for P&C)
        estimated_liability_duration = 3.5
        if inv.effective_duration is not None:
            duration_mismatch = abs(inv.effective_duration - estimated_liability_duration)
            metrics["estimated_duration_mismatch"] = round(duration_mismatch, 2)
        else:
            duration_mismatch = None

        # ── Yield Analysis ──
        yield_history = {}
        yield_values = []
        for fp in periods:
            y = safe_divide(
                fp.income_statement.net_investment_income,
                fp.balance_sheet.investments.total_invested_assets,
            )
            yield_history[fp.period_label] = round(y, 4)
            yield_values.append(y)

        metrics["yield_history"] = yield_history
        metrics["latest_book_yield"] = inv.book_yield
        metrics["latest_market_yield"] = inv.market_yield
        latest_yield = yield_values[-1]
        metrics["latest_investment_yield"] = round(latest_yield, 4)

        # Book vs market yield gap
        if inv.book_yield and inv.market_yield:
            yield_gap = inv.book_yield - inv.market_yield
            metrics["book_market_yield_gap"] = round(yield_gap, 4)

        # ── Unrealized Position ──
        metrics["unrealized_gain_loss"] = inv.unrealized_gain_loss
        unrealized_to_surplus = safe_divide(
            inv.unrealized_gain_loss,
            latest.balance_sheet.policyholder_surplus,
        )
        metrics["unrealized_to_surplus_pct"] = round(unrealized_to_surplus, 4)

        # ── Liquidity Assessment ──
        liquid_assets = inv.total_bonds + inv.total_equities + inv.cash_and_equivalents
        liquidity_ratio = safe_divide(liquid_assets, total)
        metrics["liquidity_ratio"] = round(liquidity_ratio, 4)

        # ── Concentration Risk ──
        # Simple check: equity allocation risk for an insurer
        metrics["equity_allocation_risk"] = "high" if equity_pct > 0.25 else (
            "moderate" if equity_pct > 0.15 else "low"
        )

        # ── Scoring ──
        # Yield score
        yield_score = score_metric(latest_yield, {
            "excellent": 0.045, "good": 0.035, "adequate": 0.025, "poor": 0.015,
        }, higher_is_better=True)

        # Asset quality score (bond-heavy = safer for insurers)
        quality_score = score_metric(bond_pct, {
            "excellent": 0.80, "good": 0.70, "adequate": 0.60, "poor": 0.50,
        }, higher_is_better=True)

        # Duration mismatch score
        if duration_mismatch is not None:
            duration_score = score_metric(duration_mismatch, {
                "excellent": 0.5, "good": 1.0, "adequate": 2.0, "poor": 3.0,
            }, higher_is_better=False)
        else:
            duration_score = 50.0

        # Equity risk score (lower equity = safer)
        equity_risk_score = score_metric(equity_pct, {
            "excellent": 0.05, "good": 0.15, "adequate": 0.25, "poor": 0.35,
        }, higher_is_better=False)

        # Unrealized position score
        if unrealized_to_surplus >= 0:
            unrealized_score = 75.0
        elif unrealized_to_surplus > -0.05:
            unrealized_score = 55.0
        elif unrealized_to_surplus > -0.15:
            unrealized_score = 35.0
        else:
            unrealized_score = 15.0

        composite = (
            yield_score * 0.25
            + quality_score * 0.25
            + duration_score * 0.20
            + equity_risk_score * 0.15
            + unrealized_score * 0.15
        )

        # ── Trend ──
        yield_trend_raw = trend_direction(yield_values)
        trend_map = {
            "improving": TrendDirection.IMPROVING,
            "deteriorating": TrendDirection.DETERIORATING,
            "stable": TrendDirection.STABLE,
        }
        trend = trend_map[yield_trend_raw]

        # ── Commentary ──
        commentary.append(
            f"Portfolio is {bond_pct:.0%} fixed income, {equity_pct:.0%} equities, "
            f"{alt_pct:.0%} alternatives, {cash_pct:.0%} cash"
        )

        if equity_pct > 0.20:
            commentary.append(f"Equity allocation of {equity_pct:.0%} is aggressive for an insurer — increases surplus volatility")
            warnings.append("HIGH EQUITY EXPOSURE: Equity allocation above 20% introduces significant market risk")
        elif equity_pct < 0.08:
            commentary.append("Conservative equity allocation — limited upside but stable surplus")

        if inv.effective_duration is not None:
            if duration_mismatch is not None and duration_mismatch > 2.0:
                commentary.append(
                    f"Duration mismatch of {duration_mismatch:.1f} years between assets ({inv.effective_duration:.1f}yr) "
                    f"and estimated liabilities ({estimated_liability_duration:.1f}yr) — ALM risk"
                )
                warnings.append("ALM MISMATCH: Asset duration significantly differs from liability duration")
            else:
                commentary.append(f"Duration of {inv.effective_duration:.1f} years is reasonably matched to liabilities")

        if latest_yield >= 0.04:
            commentary.append(f"Strong investment yield of {latest_yield:.2%}")
        elif latest_yield >= 0.03:
            commentary.append(f"Adequate investment yield of {latest_yield:.2%}")
        else:
            commentary.append(f"Below-average investment yield of {latest_yield:.2%}")

        if unrealized_to_surplus < -0.10:
            commentary.append(
                f"Unrealized losses of ${abs(inv.unrealized_gain_loss):.0f}M represent "
                f"{abs(unrealized_to_surplus):.1%} of surplus — potential capital impairment"
            )
            warnings.append("UNREALIZED LOSSES: Significant unrealized losses relative to surplus")

        return AnalysisResult(
            module_name=self.name,
            score=round(composite, 1),
            grade=AnalysisResult.score_to_grade(composite),
            trend=trend,
            metrics=metrics,
            commentary=commentary,
            warnings=warnings,
        )
