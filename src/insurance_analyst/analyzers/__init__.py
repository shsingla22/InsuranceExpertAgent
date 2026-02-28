"""Insurance company analysis modules."""

from insurance_analyst.analyzers.profitability import ProfitabilityAnalyzer
from insurance_analyst.analyzers.capital import CapitalSolvencyAnalyzer
from insurance_analyst.analyzers.investment import InvestmentAnalyzer
from insurance_analyst.analyzers.policy import PolicyAnalyzer
from insurance_analyst.analyzers.risk import RiskAssessmentAnalyzer
from insurance_analyst.analyzers.growth import GrowthOpportunityAnalyzer

__all__ = [
    "ProfitabilityAnalyzer",
    "CapitalSolvencyAnalyzer",
    "InvestmentAnalyzer",
    "PolicyAnalyzer",
    "RiskAssessmentAnalyzer",
    "GrowthOpportunityAnalyzer",
]
