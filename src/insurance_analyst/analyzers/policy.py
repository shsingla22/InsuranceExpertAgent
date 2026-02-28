"""Policy-level and line-of-business deep-dive analysis.

Covers loss development triangles, reserve adequacy, pricing discipline,
persistency, and claims frequency/severity trends.
"""

from __future__ import annotations

from insurance_analyst.analyzers.base import AnalysisResult, BaseAnalyzer
from insurance_analyst.ingestion.parsers import safe_divide, trend_direction
from insurance_analyst.models.company import InsuranceCompany
from insurance_analyst.models.enums import TrendDirection
from insurance_analyst.models.lob import LOBData


class PolicyAnalyzer(BaseAnalyzer):
    @property
    def name(self) -> str:
        return "Policy & LOB Deep-Dive"

    def analyze(self, company: InsuranceCompany) -> AnalysisResult:
        periods = self._require_financials(company, min_years=2)
        metrics: dict = {}
        commentary: list[str] = []
        warnings: list[str] = []

        years = company.years_available()
        if not years:
            return AnalysisResult(
                module_name=self.name, score=50, grade="C",
                commentary=["Insufficient LOB data for analysis"],
            )

        latest_year = years[-1]
        latest_lobs = company.lob_for_year(latest_year)

        # ── LOB Mix Analysis ──
        lob_summary = {}
        total_npw = sum(l.net_premiums_written for l in latest_lobs)
        for lob in latest_lobs:
            mix_pct = safe_divide(lob.net_premiums_written, total_npw)
            lob_summary[lob.lob.value] = {
                "npw": lob.net_premiums_written,
                "mix_pct": round(mix_pct, 4),
                "loss_ratio": lob.loss_ratio,
                "combined_ratio": lob.combined_ratio,
                "retention_rate": lob.retention_rate,
                "policy_count": lob.policy_count,
            }
        metrics["lob_mix"] = lob_summary
        metrics["number_of_lobs"] = len(latest_lobs)

        # ── LOB Diversification Score ──
        # Herfindahl-Hirschman Index on premium mix
        mix_pcts = [safe_divide(l.net_premiums_written, total_npw) for l in latest_lobs]
        hhi = sum(p ** 2 for p in mix_pcts)
        metrics["premium_hhi"] = round(hhi, 4)
        # HHI: 0.1 = very diversified, 1.0 = single-LOB

        # ── Combined Ratio by LOB ──
        lob_cr_details = {}
        worst_lob = None
        worst_cr = 0.0
        best_lob = None
        best_cr = 2.0
        for lob in latest_lobs:
            if lob.combined_ratio is not None:
                lob_cr_details[lob.lob.value] = round(lob.combined_ratio, 4)
                if lob.combined_ratio > worst_cr:
                    worst_cr = lob.combined_ratio
                    worst_lob = lob.lob.value
                if lob.combined_ratio < best_cr:
                    best_cr = lob.combined_ratio
                    best_lob = lob.lob.value
        metrics["lob_combined_ratios"] = lob_cr_details

        # ── Retention / Persistency Analysis ──
        retention_details = {}
        retention_values = []
        for lob in latest_lobs:
            if lob.retention_rate is not None:
                retention_details[lob.lob.value] = lob.retention_rate
                retention_values.append(lob.retention_rate)
        metrics["retention_by_lob"] = retention_details
        avg_retention = sum(retention_values) / len(retention_values) if retention_values else None
        metrics["avg_retention_rate"] = round(avg_retention, 4) if avg_retention else None

        # ── Retention Trend (multi-year) ──
        if len(years) >= 3:
            # Track retention for each LOB over time
            retention_trends = {}
            for lob_type in {l.lob for l in company.lob_data}:
                yearly_retention = []
                for yr in years:
                    yr_lobs = [l for l in company.lob_data if l.year == yr and l.lob == lob_type]
                    if yr_lobs and yr_lobs[0].retention_rate is not None:
                        yearly_retention.append(yr_lobs[0].retention_rate)
                if len(yearly_retention) >= 3:
                    retention_trends[lob_type.value] = {
                        "values": [round(r, 3) for r in yearly_retention],
                        "trend": trend_direction(yearly_retention),
                    }
            metrics["retention_trends"] = retention_trends

        # ── Loss Triangle Analysis ──
        triangle_results = {}
        reserve_adequacy_scores = []

        for lob in company.lob_data:
            if lob.loss_triangle is None:
                continue

            tri = lob.loss_triangle
            factors = tri.compute_age_to_age_factors()
            ultimates = tri.compute_ultimate_losses(tail_factor=1.02)
            ibnr = tri.compute_ibnr(tail_factor=1.02)
            volatility = tri.development_factor_volatility()

            total_ultimate = sum(ultimates)
            total_ibnr = sum(ibnr)

            # Reserve adequacy: compare IBNR to carried reserves
            # Higher IBNR-to-ultimate ratio = more reserve development needed
            ibnr_to_ultimate = safe_divide(total_ibnr, total_ultimate)

            triangle_results[lob.lob.value] = {
                "origin_years": tri.origin_years,
                "age_to_age_factors": factors,
                "ultimate_losses": ultimates,
                "ibnr_by_year": ibnr,
                "total_ultimate": round(total_ultimate, 2),
                "total_ibnr": round(total_ibnr, 2),
                "ibnr_to_ultimate_pct": round(ibnr_to_ultimate, 4),
                "development_volatility": volatility,
            }

            # Score: low IBNR-to-ultimate and low volatility = well reserved
            avg_vol = None
            vol_values = [v for v in volatility if v is not None]
            if vol_values:
                avg_vol = sum(vol_values) / len(vol_values)

            # Reserve adequacy scoring
            if ibnr_to_ultimate < 0.05:
                reserve_score = 90  # Well developed, minimal IBNR
            elif ibnr_to_ultimate < 0.10:
                reserve_score = 75
            elif ibnr_to_ultimate < 0.20:
                reserve_score = 55
            else:
                reserve_score = 30  # Large IBNR = uncertain reserves

            if avg_vol is not None and avg_vol > 0.10:
                reserve_score -= 15  # Volatile development = risky
            reserve_adequacy_scores.append(max(0, reserve_score))

        metrics["loss_triangles"] = triangle_results

        # ── LOB Combined Ratio Trends ──
        lob_cr_trends = {}
        if len(years) >= 3:
            for lob_type in {l.lob for l in company.lob_data}:
                cr_series = []
                for yr in years:
                    yr_lobs = [l for l in company.lob_data if l.year == yr and l.lob == lob_type]
                    if yr_lobs and yr_lobs[0].combined_ratio is not None:
                        cr_series.append(yr_lobs[0].combined_ratio)
                if len(cr_series) >= 3:
                    # Negate because lower CR is better
                    lob_cr_trends[lob_type.value] = {
                        "values": [round(c, 4) for c in cr_series],
                        "trend": trend_direction([-c for c in cr_series]),
                    }
            metrics["lob_cr_trends"] = lob_cr_trends

        # ── Policy Growth Trends ──
        if len(years) >= 2:
            growth_by_lob = {}
            for lob_type in {l.lob for l in latest_lobs}:
                first_yr_lobs = [l for l in company.lob_data if l.year == years[0] and l.lob == lob_type]
                last_yr_lobs = [l for l in company.lob_data if l.year == latest_year and l.lob == lob_type]
                if first_yr_lobs and last_yr_lobs:
                    npw_growth = safe_divide(
                        last_yr_lobs[0].net_premiums_written - first_yr_lobs[0].net_premiums_written,
                        abs(first_yr_lobs[0].net_premiums_written),
                    )
                    growth_by_lob[lob_type.value] = round(npw_growth, 4)
            metrics["npw_growth_by_lob"] = growth_by_lob

        # ── Scoring ──
        scores = []

        # Diversification (inverse HHI)
        if hhi <= 0.20:
            div_score = 90
        elif hhi <= 0.35:
            div_score = 70
        elif hhi <= 0.50:
            div_score = 50
        else:
            div_score = 30
        scores.append(div_score * 0.15)

        # Average LOB combined ratio
        lob_crs = [l.combined_ratio for l in latest_lobs if l.combined_ratio is not None]
        if lob_crs:
            avg_lob_cr = sum(lob_crs) / len(lob_crs)
            if avg_lob_cr < 0.92:
                cr_score = 90
            elif avg_lob_cr < 0.97:
                cr_score = 75
            elif avg_lob_cr < 1.02:
                cr_score = 55
            else:
                cr_score = 25
            scores.append(cr_score * 0.30)
        else:
            scores.append(50 * 0.30)

        # Retention
        if avg_retention is not None:
            if avg_retention >= 0.90:
                ret_score = 90
            elif avg_retention >= 0.85:
                ret_score = 75
            elif avg_retention >= 0.78:
                ret_score = 55
            else:
                ret_score = 30
            scores.append(ret_score * 0.20)
        else:
            scores.append(50 * 0.20)

        # Reserve adequacy
        if reserve_adequacy_scores:
            avg_reserve_score = sum(reserve_adequacy_scores) / len(reserve_adequacy_scores)
            scores.append(avg_reserve_score * 0.35)
        else:
            scores.append(50 * 0.35)

        composite = sum(scores)

        # ── Trend ──
        # Determine overall LOB trend from CR trends
        improving_count = sum(1 for v in lob_cr_trends.values() if v.get("trend") == "improving")
        deteriorating_count = sum(1 for v in lob_cr_trends.values() if v.get("trend") == "deteriorating")
        if improving_count > deteriorating_count:
            trend = TrendDirection.IMPROVING
        elif deteriorating_count > improving_count:
            trend = TrendDirection.DETERIORATING
        else:
            trend = TrendDirection.STABLE

        # ── Commentary ──
        commentary.append(f"Writing across {len(latest_lobs)} lines of business (HHI: {hhi:.2f})")
        if hhi > 0.45:
            commentary.append("Highly concentrated premium base — limited diversification benefit")
            warnings.append(f"CONCENTRATION: Premium HHI of {hhi:.2f} indicates heavy LOB concentration")
        elif hhi < 0.25:
            commentary.append("Well-diversified across multiple lines of business")

        if best_lob:
            commentary.append(f"Best performing line: {best_lob} at {best_cr:.1%} combined ratio")
        if worst_lob and worst_cr > 1.0:
            commentary.append(f"Worst performing line: {worst_lob} at {worst_cr:.1%} combined ratio — underwriting losses")
            warnings.append(f"LOB LOSSES: {worst_lob} producing underwriting losses at {worst_cr:.1%} CR")

        if avg_retention is not None:
            if avg_retention >= 0.88:
                commentary.append(f"Strong customer retention at {avg_retention:.1%} average")
            elif avg_retention < 0.78:
                commentary.append(f"Weak retention at {avg_retention:.1%} — customer churn concern")
                warnings.append(f"LOW RETENTION: Average retention of {avg_retention:.1%} well below industry standard")

        # Triangle observations
        for lob_name, tri_result in triangle_results.items():
            ibnr_pct = tri_result["ibnr_to_ultimate_pct"]
            if ibnr_pct > 0.15:
                commentary.append(
                    f"{lob_name}: {ibnr_pct:.1%} IBNR-to-ultimate ratio suggests significant unreported losses"
                )
            vol = tri_result.get("development_volatility", [])
            high_vol = [v for v in vol if v is not None and v > 0.08]
            if high_vol:
                commentary.append(f"{lob_name}: High development factor volatility — reserve uncertainty")

        # Declining retention warnings
        for lob_name, rt in metrics.get("retention_trends", {}).items():
            if rt["trend"] == "deteriorating":
                warnings.append(f"DECLINING RETENTION: {lob_name} showing deteriorating policy renewal rates")

        return AnalysisResult(
            module_name=self.name,
            score=round(composite, 1),
            grade=AnalysisResult.score_to_grade(composite),
            trend=trend,
            metrics=metrics,
            commentary=commentary,
            warnings=warnings,
        )
