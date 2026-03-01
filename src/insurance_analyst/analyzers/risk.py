"""Multi-category risk assessment — catastrophe, reserve, credit, market, operational, regulatory, strategic, litigation."""

from __future__ import annotations

from insurance_analyst.analyzers.base import AnalysisResult, BaseAnalyzer
from insurance_analyst.ingestion.parsers import safe_divide, trend_direction
from insurance_analyst.models.company import InsuranceCompany
from insurance_analyst.models.enums import LOBType, RiskCategory, TrendDirection


# LOBs that are sensitive to catastrophe events
CAT_SENSITIVE_LOBS = {
    LOBType.HOMEOWNERS, LOBType.COMMERCIAL_PROPERTY,
    LOBType.INLAND_MARINE, LOBType.OCEAN_MARINE,
    LOBType.PROPERTY_REINSURANCE,
}

# Long-tail LOBs where reserve risk is elevated
LONG_TAIL_LOBS = {
    LOBType.GENERAL_LIABILITY, LOBType.WORKERS_COMPENSATION,
    LOBType.PROFESSIONAL_LIABILITY, LOBType.DIRECTORS_AND_OFFICERS,
    LOBType.MEDICAL_MALPRACTICE, LOBType.PRODUCT_LIABILITY,
    LOBType.UMBRELLA_EXCESS, LOBType.CASUALTY_REINSURANCE,
}


class RiskAssessmentAnalyzer(BaseAnalyzer):
    @property
    def name(self) -> str:
        return "Risk Assessment"

    def analyze(self, company: InsuranceCompany) -> AnalysisResult:
        periods = self._require_financials(company, min_years=2)
        metrics: dict = {}
        commentary: list[str] = []
        warnings: list[str] = []

        latest = periods[-1]
        bs = latest.balance_sheet
        inc = latest.income_statement
        surplus = bs.policyholder_surplus

        # Score each risk category on 1-10 scale (10 = most risky)
        risk_scores: dict[str, dict] = {}

        # ── 1. Catastrophe Risk ──
        cat_score = self._score_catastrophe_risk(company, latest)
        risk_scores[RiskCategory.CATASTROPHE.value] = cat_score

        # ── 2. Reserve Risk ──
        reserve_score = self._score_reserve_risk(company, latest)
        risk_scores[RiskCategory.RESERVE.value] = reserve_score

        # ── 3. Credit Risk ──
        credit_score = self._score_credit_risk(company, latest)
        risk_scores[RiskCategory.CREDIT.value] = credit_score

        # ── 4. Market / ALM Risk ──
        market_score = self._score_market_risk(company, latest)
        risk_scores[RiskCategory.MARKET_ALM.value] = market_score

        # ── 5. Operational Risk ──
        operational_score = self._score_operational_risk(company, periods)
        risk_scores[RiskCategory.OPERATIONAL.value] = operational_score

        # ── 6. Regulatory Risk ──
        regulatory_score = self._score_regulatory_risk(company, periods)
        risk_scores[RiskCategory.REGULATORY.value] = regulatory_score

        # ── 7. Strategic Risk ──
        strategic_score = self._score_strategic_risk(company, periods)
        risk_scores[RiskCategory.STRATEGIC.value] = strategic_score

        # ── 8. Litigation Risk ──
        litigation_score = self._score_litigation_risk(company)
        risk_scores[RiskCategory.LITIGATION.value] = litigation_score

        metrics["risk_scores"] = risk_scores

        # ── Composite Risk Score ──
        weights = {
            RiskCategory.CATASTROPHE.value: 0.15,
            RiskCategory.RESERVE.value: 0.20,
            RiskCategory.CREDIT.value: 0.10,
            RiskCategory.MARKET_ALM.value: 0.12,
            RiskCategory.OPERATIONAL.value: 0.12,
            RiskCategory.REGULATORY.value: 0.10,
            RiskCategory.STRATEGIC.value: 0.13,
            RiskCategory.LITIGATION.value: 0.08,
        }

        weighted_risk = sum(
            risk_scores[cat]["score"] * weights.get(cat, 0.1)
            for cat in risk_scores
        )
        metrics["composite_risk_score"] = round(weighted_risk, 2)

        # Convert to 0-100 analysis score (inverse: low risk = high score)
        # Risk score is 1-10; 1 = low risk = score 95; 10 = high risk = score 5
        composite = max(0, min(100, 105 - weighted_risk * 10))

        # ── Identify top risks ──
        sorted_risks = sorted(risk_scores.items(), key=lambda x: x[1]["score"], reverse=True)
        top_risks = sorted_risks[:3]
        metrics["top_3_risks"] = [
            {"category": r[0], "score": r[1]["score"], "detail": r[1]["detail"]}
            for r in top_risks
        ]

        # ── Trend ──
        # Compare risk-indicative metrics over time
        risk_indicators = []
        for fp in periods:
            # Simple composite: leverage + loss ratio trend
            lev = safe_divide(fp.income_statement.net_premiums_written, fp.balance_sheet.policyholder_surplus)
            lr = safe_divide(fp.income_statement.losses_and_lae_incurred, fp.income_statement.net_premiums_earned)
            risk_indicators.append(lev + lr)

        risk_trend_raw = trend_direction([-r for r in risk_indicators])  # negate: lower risk is improving
        trend_map = {
            "improving": TrendDirection.IMPROVING,
            "deteriorating": TrendDirection.DETERIORATING,
            "stable": TrendDirection.STABLE,
        }
        trend = trend_map[risk_trend_raw]

        # ── Commentary ──
        commentary.append(f"Composite risk score: {weighted_risk:.1f}/10 (lower is better)")

        for cat, data in top_risks:
            level = "HIGH" if data["score"] >= 7 else "ELEVATED" if data["score"] >= 5 else "MODERATE"
            commentary.append(f"{cat.replace('_', ' ').title()} Risk: {level} ({data['score']:.0f}/10) — {data['detail']}")
            if data["score"] >= 7:
                warnings.append(f"HIGH {cat.upper()} RISK: {data['detail']}")

        low_risks = [r for r in sorted_risks if r[1]["score"] <= 3]
        if low_risks:
            low_names = [r[0].replace("_", " ").title() for r in low_risks]
            commentary.append(f"Well-managed risk areas: {', '.join(low_names)}")

        return AnalysisResult(
            module_name=self.name,
            score=round(composite, 1),
            grade=AnalysisResult.score_to_grade(composite),
            trend=trend,
            metrics=metrics,
            commentary=commentary,
            warnings=warnings,
        )

    def _score_catastrophe_risk(self, company: InsuranceCompany, latest) -> dict:
        # Check exposure to cat-sensitive lines
        cat_npw = 0.0
        total_npw = latest.income_statement.net_premiums_written
        latest_year = latest.year

        for lob in company.lob_data:
            if lob.year == latest_year and lob.lob in CAT_SENSITIVE_LOBS:
                cat_npw += lob.net_premiums_written

        cat_pct = safe_divide(cat_npw, total_npw)
        cat_to_surplus = safe_divide(cat_npw, latest.balance_sheet.policyholder_surplus)

        # Florida domicile increases hurricane risk
        geo_factor = 1.5 if company.domicile_state in ("FL", "TX", "LA", "SC") else 1.0

        raw_score = min(10, cat_pct * 10 + cat_to_surplus * 3 + (geo_factor - 1) * 2)
        score = max(1, round(raw_score, 0))

        detail = f"Cat-sensitive lines at {cat_pct:.0%} of NPW; cat-to-surplus {cat_to_surplus:.1f}x"
        return {"score": score, "detail": detail, "cat_pct": round(cat_pct, 4), "cat_to_surplus": round(cat_to_surplus, 2)}

    def _score_reserve_risk(self, company: InsuranceCompany, latest) -> dict:
        surplus = latest.balance_sheet.policyholder_surplus
        reserves = latest.balance_sheet.loss_reserves
        reserve_leverage = safe_divide(reserves, surplus)

        # Long-tail LOB exposure
        long_tail_npw = 0.0
        total_npw = latest.income_statement.net_premiums_written
        for lob in company.lob_data:
            if lob.year == latest.year and lob.lob in LONG_TAIL_LOBS:
                long_tail_npw += lob.net_premiums_written
        long_tail_pct = safe_divide(long_tail_npw, total_npw)

        # Check triangle volatility if available
        avg_volatility = 0.0
        tri_count = 0
        for lob in company.lob_data:
            if lob.loss_triangle:
                vol = lob.loss_triangle.development_factor_volatility()
                vol_vals = [v for v in vol if v is not None]
                if vol_vals:
                    avg_volatility += sum(vol_vals) / len(vol_vals)
                    tri_count += 1
        if tri_count:
            avg_volatility /= tri_count

        raw_score = min(10, reserve_leverage * 1.5 + long_tail_pct * 3 + avg_volatility * 20)
        score = max(1, round(raw_score, 0))

        detail = f"Reserve leverage {reserve_leverage:.1f}x; {long_tail_pct:.0%} long-tail exposure"
        return {"score": score, "detail": detail, "reserve_leverage": round(reserve_leverage, 2)}

    def _score_credit_risk(self, company: InsuranceCompany, latest) -> dict:
        bs = latest.balance_sheet
        surplus = bs.policyholder_surplus
        inv = bs.investments

        # Reinsurance counterparty risk
        reins_to_surplus = safe_divide(bs.reinsurance_recoverables, surplus)

        # Investment credit quality
        below_ig_pct = 0.0
        if inv.total_invested_assets > 0:
            # Estimate: equities + alternatives are "below IG equivalent" for credit scoring
            risky_assets = inv.total_equities + inv.alternative_investments + inv.mortgage_loans
            below_ig_pct = safe_divide(risky_assets, inv.total_invested_assets)

        raw_score = min(10, reins_to_surplus * 5 + below_ig_pct * 8)
        score = max(1, round(raw_score, 0))

        detail = f"Reinsurance recoverables {reins_to_surplus:.0%} of surplus; {below_ig_pct:.0%} non-IG assets"
        return {"score": score, "detail": detail}

    def _score_market_risk(self, company: InsuranceCompany, latest) -> dict:
        inv = latest.balance_sheet.investments
        surplus = latest.balance_sheet.policyholder_surplus

        equity_pct = safe_divide(inv.total_equities, inv.total_invested_assets)
        duration = inv.effective_duration or 4.0
        unrealized_impact = safe_divide(abs(min(0, inv.unrealized_gain_loss)), surplus)

        # Duration mismatch from liabilities (~3.5yr for P&C)
        dur_mismatch = abs(duration - 3.5)

        raw_score = min(10, equity_pct * 12 + dur_mismatch * 1.5 + unrealized_impact * 8)
        score = max(1, round(raw_score, 0))

        detail = f"Equity {equity_pct:.0%}; duration {duration:.1f}yr (mismatch {dur_mismatch:.1f}yr)"
        return {"score": score, "detail": detail}

    def _score_operational_risk(self, company: InsuranceCompany, periods: list) -> dict:
        # Expense ratio trend and level
        expense_ratios = []
        for fp in periods:
            er = safe_divide(fp.income_statement.total_operating_expenses, fp.income_statement.net_premiums_written)
            expense_ratios.append(er)

        latest_er = expense_ratios[-1]
        er_trend = trend_direction(expense_ratios)

        raw_score = 3.0  # Base
        if latest_er > 0.34:
            raw_score += 3
        elif latest_er > 0.30:
            raw_score += 1
        if er_trend == "improving":
            raw_score -= 1
        elif er_trend == "deteriorating":
            raw_score += 2

        score = max(1, min(10, round(raw_score, 0)))
        detail = f"Expense ratio {latest_er:.1%}, trend {er_trend}"
        return {"score": score, "detail": detail}

    def _score_regulatory_risk(self, company: InsuranceCompany, periods: list) -> dict:
        # RBC trend
        rbc_values = []
        for fp in periods:
            if fp.statutory:
                rbc_values.append(fp.statutory.rbc_ratio)

        latest_rbc = rbc_values[-1] if rbc_values else 300

        raw_score = 2.0  # Base
        if latest_rbc < 200:
            raw_score += 5
        elif latest_rbc < 250:
            raw_score += 3
        elif latest_rbc < 300:
            raw_score += 1

        if len(rbc_values) >= 2:
            rbc_trend = trend_direction(rbc_values)
            if rbc_trend == "deteriorating":
                raw_score += 2

        score = max(1, min(10, round(raw_score, 0)))
        detail = f"RBC ratio {latest_rbc:.0f}%"
        return {"score": score, "detail": detail}

    def _score_strategic_risk(self, company: InsuranceCompany, periods: list) -> dict:
        # Premium growth trend
        npw_values = [fp.income_statement.net_premiums_written for fp in periods]
        growth_trend = trend_direction(npw_values)

        # LOB count — fewer = more concentrated = more strategic risk
        latest_year = periods[-1].year
        lob_count = len(company.lob_for_year(latest_year))

        raw_score = 3.0
        if growth_trend == "deteriorating":
            raw_score += 3
        elif growth_trend == "stable":
            raw_score += 1

        if lob_count <= 2:
            raw_score += 2
        elif lob_count <= 3:
            raw_score += 1

        score = max(1, min(10, round(raw_score, 0)))
        detail = f"Growth trend {growth_trend}; {lob_count} active LOBs"
        return {"score": score, "detail": detail}

    def _score_litigation_risk(self, company: InsuranceCompany) -> dict:
        # Based on LOB exposure to litigation-heavy lines
        litigation_lobs = {
            LOBType.GENERAL_LIABILITY, LOBType.PROFESSIONAL_LIABILITY,
            LOBType.DIRECTORS_AND_OFFICERS, LOBType.MEDICAL_MALPRACTICE,
            LOBType.PRODUCT_LIABILITY,
        }

        lit_npw = 0.0
        total_npw = 0.0
        for lob in company.lob_data:
            if lob.year == company.years_available()[-1] if company.years_available() else 0:
                total_npw += lob.net_premiums_written
                if lob.lob in litigation_lobs:
                    lit_npw += lob.net_premiums_written

        lit_pct = safe_divide(lit_npw, total_npw)
        raw_score = max(1, min(10, round(2 + lit_pct * 12, 0)))

        detail = f"Litigation-sensitive LOBs at {lit_pct:.0%} of writings"
        return {"score": raw_score, "detail": detail}
