"""Tests for analysis modules."""

import pytest

from insurance_analyst.analyzers.profitability import ProfitabilityAnalyzer
from insurance_analyst.analyzers.capital import CapitalSolvencyAnalyzer
from insurance_analyst.analyzers.investment import InvestmentAnalyzer
from insurance_analyst.analyzers.policy import PolicyAnalyzer
from insurance_analyst.analyzers.risk import RiskAssessmentAnalyzer
from insurance_analyst.analyzers.growth import GrowthOpportunityAnalyzer
from insurance_analyst.ingestion.sample_data import SampleDataGenerator


@pytest.fixture
def sample_data():
    return SampleDataGenerator()


@pytest.fixture
def safeharbor(sample_data):
    return sample_data.load_company("SAFE")


@pytest.fixture
def stormshield(sample_data):
    return sample_data.load_company("STRM")


class TestProfitabilityAnalyzer:
    def test_safeharbor_scores_well(self, safeharbor):
        analyzer = ProfitabilityAnalyzer()
        result = analyzer.analyze(safeharbor)
        assert result.score > 60
        assert result.grade in ("A", "B")
        assert "combined_ratio_history" in result.metrics
        assert result.metrics["latest_combined_ratio"] < 1.0

    def test_stormshield_scores_poorly(self, stormshield):
        analyzer = ProfitabilityAnalyzer()
        result = analyzer.analyze(stormshield)
        assert result.score < 50
        assert result.metrics["latest_combined_ratio"] > 1.0
        assert len(result.warnings) > 0

    def test_has_all_key_metrics(self, safeharbor):
        analyzer = ProfitabilityAnalyzer()
        result = analyzer.analyze(safeharbor)
        for key in ["latest_combined_ratio", "latest_loss_ratio", "latest_expense_ratio",
                     "latest_roe", "investment_yield", "underwriting_leverage"]:
            assert key in result.metrics


class TestCapitalSolvencyAnalyzer:
    def test_safeharbor_strong_capital(self, safeharbor):
        analyzer = CapitalSolvencyAnalyzer()
        result = analyzer.analyze(safeharbor)
        assert result.score > 60
        assert result.metrics["latest_rbc_ratio"] > 300
        assert "stress_tests" in result.metrics

    def test_stormshield_weaker_capital(self, stormshield):
        analyzer = CapitalSolvencyAnalyzer()
        result = analyzer.analyze(stormshield)
        # StormShield should have lower capital score
        safe_analyzer = CapitalSolvencyAnalyzer()
        safe_result = safe_analyzer.analyze(stormshield)
        assert result.metrics["latest_rbc_ratio"] < 300

    def test_stress_tests_run(self, safeharbor):
        analyzer = CapitalSolvencyAnalyzer()
        result = analyzer.analyze(safeharbor)
        stress = result.metrics["stress_tests"]
        assert "catastrophe_1_in_100" in stress
        assert "interest_rate_200bp" in stress
        assert "equity_decline_30pct" in stress
        assert "adverse_reserve_10pct" in stress
        assert "combined_cat_equity" in stress
        for scenario in stress.values():
            assert "post_stress_rbc" in scenario


class TestInvestmentAnalyzer:
    def test_safeharbor_investment_quality(self, safeharbor):
        analyzer = InvestmentAnalyzer()
        result = analyzer.analyze(safeharbor)
        assert result.score > 50
        assert "asset_allocation" in result.metrics
        assert result.metrics["asset_allocation"]["bonds_pct"] > 0.5

    def test_stormshield_higher_equity_risk(self, stormshield):
        analyzer = InvestmentAnalyzer()
        result = analyzer.analyze(stormshield)
        assert result.metrics["asset_allocation"]["equities_pct"] > 0.15


class TestPolicyAnalyzer:
    def test_safeharbor_diversified(self, safeharbor):
        analyzer = PolicyAnalyzer()
        result = analyzer.analyze(safeharbor)
        assert result.metrics["number_of_lobs"] >= 4
        assert result.metrics["premium_hhi"] < 0.30

    def test_stormshield_concentrated(self, stormshield):
        analyzer = PolicyAnalyzer()
        result = analyzer.analyze(stormshield)
        assert result.metrics["premium_hhi"] > 0.30

    def test_loss_triangle_analysis(self, safeharbor):
        analyzer = PolicyAnalyzer()
        result = analyzer.analyze(safeharbor)
        triangles = result.metrics.get("loss_triangles", {})
        assert len(triangles) > 0
        for lob_name, tri_data in triangles.items():
            assert "age_to_age_factors" in tri_data
            assert "ultimate_losses" in tri_data
            assert "ibnr_by_year" in tri_data


class TestRiskAssessmentAnalyzer:
    def test_safeharbor_lower_risk(self, safeharbor):
        analyzer = RiskAssessmentAnalyzer()
        result = analyzer.analyze(safeharbor)
        assert result.metrics["composite_risk_score"] < 6
        assert len(result.metrics["risk_scores"]) == 8

    def test_stormshield_higher_risk(self, stormshield):
        analyzer = RiskAssessmentAnalyzer()
        result = analyzer.analyze(stormshield)
        # Florida-domiciled, cat-heavy = higher cat risk
        cat_score = result.metrics["risk_scores"]["catastrophe"]["score"]
        assert cat_score >= 4

    def test_all_risk_categories_scored(self, safeharbor):
        analyzer = RiskAssessmentAnalyzer()
        result = analyzer.analyze(safeharbor)
        expected_categories = [
            "catastrophe", "reserve", "credit", "market_alm",
            "operational", "regulatory", "strategic", "litigation",
        ]
        for cat in expected_categories:
            assert cat in result.metrics["risk_scores"]
            score = result.metrics["risk_scores"][cat]["score"]
            assert 1 <= score <= 10


class TestGrowthOpportunityAnalyzer:
    def test_safeharbor_growing(self, safeharbor):
        analyzer = GrowthOpportunityAnalyzer()
        result = analyzer.analyze(safeharbor)
        assert result.metrics["npw_cagr"] > 0.03
        assert result.metrics["npw_trend"] == "improving"

    def test_stormshield_shrinking(self, stormshield):
        analyzer = GrowthOpportunityAnalyzer()
        result = analyzer.analyze(stormshield)
        assert result.metrics["npw_cagr"] < 0
        assert result.metrics["npw_trend"] == "deteriorating"
