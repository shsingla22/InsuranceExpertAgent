"""Tests for recommendation engine, peer comparison, and scenario analysis."""

import pytest

from insurance_analyst.ingestion.sample_data import SampleDataGenerator
from insurance_analyst.recommendation.engine import RecommendationEngine
from insurance_analyst.recommendation.peer_comparison import PeerComparison
from insurance_analyst.recommendation.scenario import ScenarioAnalyzer


@pytest.fixture
def sample_data():
    return SampleDataGenerator()


@pytest.fixture
def safeharbor(sample_data):
    return sample_data.load_company("SAFE")


@pytest.fixture
def stormshield(sample_data):
    return sample_data.load_company("STRM")


class TestRecommendationEngine:
    def test_safeharbor_buy_recommendation(self, safeharbor):
        engine = RecommendationEngine()
        result = engine.analyze(safeharbor)
        assert result.recommendation.value in ("STRONG BUY", "BUY")
        assert result.composite_score > 60
        assert result.conviction.value in ("high", "medium")
        assert len(result.key_thesis) > 0
        assert len(result.pillar_scores) == 6

    def test_stormshield_sell_recommendation(self, stormshield):
        engine = RecommendationEngine()
        result = engine.analyze(stormshield)
        assert result.recommendation.value in ("SELL", "STRONG SELL")
        assert result.composite_score < 45
        assert len(result.all_warnings) > 0

    def test_scores_are_bounded(self, safeharbor):
        engine = RecommendationEngine()
        result = engine.analyze(safeharbor)
        assert 0 <= result.composite_score <= 100
        for score in result.pillar_scores.values():
            assert 0 <= score <= 100

    def test_all_pillars_present(self, safeharbor):
        engine = RecommendationEngine()
        result = engine.analyze(safeharbor)
        expected = {
            "Profitability", "Capital & Solvency", "Policy & LOB Deep-Dive",
            "Investment Portfolio", "Growth & Opportunity", "Risk Assessment",
        }
        assert set(result.pillar_scores.keys()) == expected


class TestPeerComparison:
    def test_peer_comparison_runs(self, safeharbor, stormshield):
        peer_comp = PeerComparison()
        result = peer_comp.compare(safeharbor, [stormshield])
        assert result.target_company == "SAFE"
        assert result.ranking in (1, 2)
        assert result.total_peers == 2
        assert len(result.metrics) > 0

    def test_safeharbor_ranks_higher(self, safeharbor, stormshield):
        peer_comp = PeerComparison()
        result = peer_comp.compare(safeharbor, [stormshield])
        assert result.ranking == 1  # SAFE should rank #1
        assert result.relative_score > 50


class TestScenarioAnalyzer:
    def test_scenarios_generated(self, safeharbor):
        analyzer = ScenarioAnalyzer()
        result = analyzer.analyze(safeharbor)
        assert result.bull_case.probability == 0.25
        assert result.base_case.probability == 0.50
        assert result.bear_case.probability == 0.25

        # Bull > Base > Bear for CR (lower = better)
        assert result.bull_case.projected_combined_ratio < result.base_case.projected_combined_ratio
        assert result.base_case.projected_combined_ratio < result.bear_case.projected_combined_ratio

    def test_expected_bvps_computed(self, safeharbor):
        analyzer = ScenarioAnalyzer()
        result = analyzer.analyze(safeharbor)
        assert result.expected_value_bvps is not None
        assert result.expected_value_bvps > 0

    def test_probabilities_sum_to_one(self, safeharbor):
        analyzer = ScenarioAnalyzer()
        result = analyzer.analyze(safeharbor)
        total_prob = (
            result.bull_case.probability
            + result.base_case.probability
            + result.bear_case.probability
        )
        assert total_prob == pytest.approx(1.0)
