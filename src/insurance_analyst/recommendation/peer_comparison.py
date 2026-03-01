"""Peer group comparison for relative value assessment."""

from __future__ import annotations

from pydantic import BaseModel, Field

from insurance_analyst.ingestion.parsers import safe_divide
from insurance_analyst.models.company import InsuranceCompany
from insurance_analyst.recommendation.engine import RecommendationEngine, RecommendationResult


class PeerMetric(BaseModel):
    """A single metric compared across peer group."""
    metric_name: str
    company_value: float
    peer_average: float
    peer_min: float
    peer_max: float
    percentile_rank: float = Field(description="0-100 percentile vs peers")
    better_than_avg: bool


class PeerComparisonResult(BaseModel):
    """Complete peer comparison output."""
    target_company: str
    peer_companies: list[str]
    metrics: list[PeerMetric]
    relative_score: float = Field(description="Composite relative score vs peers")
    ranking: int = Field(description="Rank within peer group (1 = best)")
    total_peers: int


class PeerComparison:
    """Compare a target company against a peer group."""

    def compare(
        self,
        target: InsuranceCompany,
        peers: list[InsuranceCompany],
        target_result: RecommendationResult | None = None,
        peer_results: list[RecommendationResult] | None = None,
    ) -> PeerComparisonResult:
        """Run peer comparison on key insurance metrics."""

        engine = RecommendationEngine()

        if target_result is None:
            target_result = engine.analyze(target)
        if peer_results is None:
            peer_results = [engine.analyze(p) for p in peers]

        all_companies = [target] + peers
        all_results = [target_result] + peer_results

        metrics: list[PeerMetric] = []

        # Compare on key insurance metrics
        metric_extractors = [
            ("Combined Ratio", self._get_combined_ratio, False),
            ("Return on Equity", self._get_roe, True),
            ("RBC Ratio", self._get_rbc, True),
            ("Net Leverage", self._get_net_leverage, False),
            ("Investment Yield", self._get_investment_yield, True),
            ("Premium Growth", self._get_premium_growth, True),
            ("Expense Ratio", self._get_expense_ratio, False),
            ("Composite Score", lambda c, r: r.composite_score, True),
        ]

        for metric_name, extractor, higher_is_better in metric_extractors:
            values = []
            target_val = None
            for i, (comp, result) in enumerate(zip(all_companies, all_results)):
                val = extractor(comp, result)
                if val is not None:
                    values.append(val)
                    if i == 0:
                        target_val = val

            if target_val is None or len(values) < 2:
                continue

            peer_vals = values[1:]
            avg = sum(peer_vals) / len(peer_vals)
            mn = min(peer_vals)
            mx = max(peer_vals)

            # Percentile rank
            if higher_is_better:
                better_count = sum(1 for v in peer_vals if target_val > v)
            else:
                better_count = sum(1 for v in peer_vals if target_val < v)
            pct_rank = (better_count / len(peer_vals)) * 100

            metrics.append(PeerMetric(
                metric_name=metric_name,
                company_value=round(target_val, 4),
                peer_average=round(avg, 4),
                peer_min=round(mn, 4),
                peer_max=round(mx, 4),
                percentile_rank=round(pct_rank, 1),
                better_than_avg=(target_val > avg) if higher_is_better else (target_val < avg),
            ))

        # Overall ranking by composite score
        all_scores = [(r.company_id, r.composite_score) for r in all_results]
        all_scores.sort(key=lambda x: x[1], reverse=True)
        ranking = next(i + 1 for i, (cid, _) in enumerate(all_scores) if cid == target.company_id)

        # Relative score: average percentile across all metrics
        if metrics:
            relative_score = sum(m.percentile_rank for m in metrics) / len(metrics)
        else:
            relative_score = 50.0

        return PeerComparisonResult(
            target_company=target.company_id,
            peer_companies=[p.company_id for p in peers],
            metrics=metrics,
            relative_score=round(relative_score, 1),
            ranking=ranking,
            total_peers=len(peers) + 1,
        )

    @staticmethod
    def _get_combined_ratio(company: InsuranceCompany, result: RecommendationResult) -> float | None:
        prof = result.analysis_results.get("Profitability")
        if prof:
            return prof.metrics.get("latest_combined_ratio")
        return None

    @staticmethod
    def _get_roe(company: InsuranceCompany, result: RecommendationResult) -> float | None:
        prof = result.analysis_results.get("Profitability")
        if prof:
            return prof.metrics.get("latest_roe")
        return None

    @staticmethod
    def _get_rbc(company: InsuranceCompany, result: RecommendationResult) -> float | None:
        cap = result.analysis_results.get("Capital & Solvency")
        if cap:
            return cap.metrics.get("latest_rbc_ratio")
        return None

    @staticmethod
    def _get_net_leverage(company: InsuranceCompany, result: RecommendationResult) -> float | None:
        cap = result.analysis_results.get("Capital & Solvency")
        if cap:
            return cap.metrics.get("net_leverage_ratio")
        return None

    @staticmethod
    def _get_investment_yield(company: InsuranceCompany, result: RecommendationResult) -> float | None:
        inv = result.analysis_results.get("Investment Portfolio")
        if inv:
            return inv.metrics.get("latest_investment_yield")
        return None

    @staticmethod
    def _get_premium_growth(company: InsuranceCompany, result: RecommendationResult) -> float | None:
        growth = result.analysis_results.get("Growth & Opportunity")
        if growth:
            return growth.metrics.get("npw_cagr")
        return None

    @staticmethod
    def _get_expense_ratio(company: InsuranceCompany, result: RecommendationResult) -> float | None:
        prof = result.analysis_results.get("Profitability")
        if prof:
            return prof.metrics.get("latest_expense_ratio")
        return None
