"""Composite scoring and recommendation engine.

Aggregates results from all six analysis modules into a single
Buy / Sell / Hold recommendation with conviction level.
"""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field

from insurance_analyst.analyzers.base import AnalysisResult
from insurance_analyst.analyzers.capital import CapitalSolvencyAnalyzer
from insurance_analyst.analyzers.growth import GrowthOpportunityAnalyzer
from insurance_analyst.analyzers.investment import InvestmentAnalyzer
from insurance_analyst.analyzers.policy import PolicyAnalyzer
from insurance_analyst.analyzers.profitability import ProfitabilityAnalyzer
from insurance_analyst.analyzers.risk import RiskAssessmentAnalyzer
from insurance_analyst.models.company import InsuranceCompany
from insurance_analyst.models.enums import ConvictionLevel, Recommendation, TrendDirection


# Default pillar weights
DEFAULT_WEIGHTS = {
    "Profitability": 0.25,
    "Capital & Solvency": 0.20,
    "Policy & LOB Deep-Dive": 0.20,
    "Investment Portfolio": 0.10,
    "Growth & Opportunity": 0.15,
    "Risk Assessment": 0.10,
}


class RecommendationResult(BaseModel):
    """Complete recommendation output."""

    company_id: str
    company_name: str
    recommendation: Recommendation
    conviction: ConvictionLevel
    composite_score: float = Field(ge=0, le=100)
    grade: str

    pillar_scores: dict[str, float]
    pillar_grades: dict[str, str]
    pillar_trends: dict[str, str]
    pillar_weights: dict[str, float]

    analysis_results: dict[str, AnalysisResult]

    key_thesis: list[str] = Field(description="Top 3 thesis points")
    top_risks: list[str] = Field(description="Top 3 risk factors")
    top_catalysts: list[str] = Field(description="Top 3 positive catalysts")

    all_warnings: list[str] = Field(default_factory=list)
    overall_trend: TrendDirection = TrendDirection.STABLE


class RecommendationEngine:
    """Aggregates all analysis modules into a final recommendation."""

    def __init__(self, weights: Optional[dict[str, float]] = None):
        self.weights = weights or DEFAULT_WEIGHTS
        self.analyzers = [
            ProfitabilityAnalyzer(),
            CapitalSolvencyAnalyzer(),
            PolicyAnalyzer(),
            InvestmentAnalyzer(),
            GrowthOpportunityAnalyzer(),
            RiskAssessmentAnalyzer(),
        ]

    def analyze(self, company: InsuranceCompany) -> RecommendationResult:
        """Run all analyzers and produce final recommendation."""

        # Run each analyzer
        results: dict[str, AnalysisResult] = {}
        for analyzer in self.analyzers:
            result = analyzer.analyze(company)
            results[result.module_name] = result

        # Compute weighted composite score
        pillar_scores = {name: r.score for name, r in results.items()}
        pillar_grades = {name: r.grade for name, r in results.items()}
        pillar_trends = {name: r.trend.value for name, r in results.items()}

        composite = sum(
            pillar_scores.get(name, 50) * weight
            for name, weight in self.weights.items()
        )
        composite = round(min(100, max(0, composite)), 1)

        # Map score to recommendation
        recommendation = self._score_to_recommendation(composite)

        # Determine conviction level based on data quality
        years_available = len(company.years_available())
        has_triangles = any(lob.loss_triangle for lob in company.lob_data)
        has_statutory = any(fp.statutory for fp in company.financials)

        if years_available >= 5 and has_triangles and has_statutory:
            conviction = ConvictionLevel.HIGH
        elif years_available >= 3:
            conviction = ConvictionLevel.MEDIUM
        else:
            conviction = ConvictionLevel.LOW

        # Overall trend — majority vote
        trend_counts = {"improving": 0, "deteriorating": 0, "stable": 0}
        for t in pillar_trends.values():
            trend_counts[t] += 1
        overall_trend_str = max(trend_counts, key=trend_counts.get)
        overall_trend = TrendDirection(overall_trend_str)

        # Aggregate warnings
        all_warnings = []
        for r in results.values():
            all_warnings.extend(r.warnings)

        # Build thesis, risks, catalysts
        key_thesis = self._build_thesis(results, recommendation, composite)
        top_risks = self._extract_top_risks(results)
        top_catalysts = self._extract_catalysts(results)

        grade = AnalysisResult.score_to_grade(composite)

        return RecommendationResult(
            company_id=company.company_id,
            company_name=company.name,
            recommendation=recommendation,
            conviction=conviction,
            composite_score=composite,
            grade=grade,
            pillar_scores=pillar_scores,
            pillar_grades=pillar_grades,
            pillar_trends=pillar_trends,
            pillar_weights=self.weights,
            analysis_results=results,
            key_thesis=key_thesis,
            top_risks=top_risks,
            top_catalysts=top_catalysts,
            all_warnings=all_warnings,
            overall_trend=overall_trend,
        )

    def _score_to_recommendation(self, score: float) -> Recommendation:
        if score >= 80:
            return Recommendation.STRONG_BUY
        elif score >= 65:
            return Recommendation.BUY
        elif score >= 45:
            return Recommendation.HOLD
        elif score >= 30:
            return Recommendation.SELL
        return Recommendation.STRONG_SELL

    def _build_thesis(
        self, results: dict[str, AnalysisResult], rec: Recommendation, score: float
    ) -> list[str]:
        thesis = []

        # Lead with the strongest pillar
        best_pillar = max(results.items(), key=lambda x: x[1].score)
        worst_pillar = min(results.items(), key=lambda x: x[1].score)

        if rec in (Recommendation.STRONG_BUY, Recommendation.BUY):
            thesis.append(
                f"Strong fundamentals led by {best_pillar[0]} (score: {best_pillar[1].score:.0f}/100)"
            )
            # Add best commentary bullet
            if best_pillar[1].commentary:
                thesis.append(best_pillar[1].commentary[0])
            # Mention main watch item
            if worst_pillar[1].score < 60 and worst_pillar[1].commentary:
                thesis.append(f"Monitor: {worst_pillar[1].commentary[0]}")
        elif rec == Recommendation.HOLD:
            thesis.append(f"Mixed picture with composite score of {score:.0f}/100")
            if best_pillar[1].commentary:
                thesis.append(f"Positive: {best_pillar[1].commentary[0]}")
            if worst_pillar[1].commentary:
                thesis.append(f"Concern: {worst_pillar[1].commentary[0]}")
        else:
            thesis.append(
                f"Fundamental weakness centered in {worst_pillar[0]} (score: {worst_pillar[1].score:.0f}/100)"
            )
            if worst_pillar[1].warnings:
                thesis.append(worst_pillar[1].warnings[0])
            if best_pillar[1].commentary:
                thesis.append(f"Partial offset: {best_pillar[1].commentary[0]}")

        return thesis[:3]

    def _extract_top_risks(self, results: dict[str, AnalysisResult]) -> list[str]:
        all_warnings = []
        for r in results.values():
            all_warnings.extend(r.warnings)
        # Deduplicate and return top 3
        seen = set()
        unique = []
        for w in all_warnings:
            if w not in seen:
                seen.add(w)
                unique.append(w)
        return unique[:3]

    def _extract_catalysts(self, results: dict[str, AnalysisResult]) -> list[str]:
        catalysts = []
        for r in results.values():
            for c in r.commentary:
                # Pick positive commentary
                positive_keywords = [
                    "strong", "excellent", "outstanding", "improving",
                    "well-", "best-in-class", "conservative", "healthy",
                    "passes all", "profitable",
                ]
                if any(kw in c.lower() for kw in positive_keywords):
                    catalysts.append(c)
        return catalysts[:3]
