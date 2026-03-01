"""Recommendation engine — composite scoring, peer comparison, scenario analysis."""

from insurance_analyst.recommendation.engine import RecommendationEngine
from insurance_analyst.recommendation.peer_comparison import PeerComparison
from insurance_analyst.recommendation.scenario import ScenarioAnalyzer

__all__ = ["RecommendationEngine", "PeerComparison", "ScenarioAnalyzer"]
