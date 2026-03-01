"""Tests for report generation."""

import pytest

from insurance_analyst.ingestion.sample_data import SampleDataGenerator
from insurance_analyst.recommendation.engine import RecommendationEngine
from insurance_analyst.recommendation.scenario import ScenarioAnalyzer
from insurance_analyst.reporting.executive_summary import ExecutiveSummaryReport
from insurance_analyst.reporting.detailed_report import DetailedReport
from insurance_analyst.reporting.risk_dashboard import RiskDashboard
from insurance_analyst.reporting.formatters import (
    format_pct, format_currency, format_ratio, format_score,
    trend_arrow, rating_color_label,
)


@pytest.fixture
def safeharbor_analysis():
    source = SampleDataGenerator()
    company = source.load_company("SAFE")
    engine = RecommendationEngine()
    result = engine.analyze(company)
    scenario = ScenarioAnalyzer().analyze(company)
    return company, result, scenario


class TestFormatters:
    def test_format_pct(self):
        assert format_pct(0.1234) == "12.3%"
        assert format_pct(None) == "N/A"

    def test_format_currency(self):
        assert format_currency(1500.0) == "$1.5B"
        assert format_currency(500.0) == "$500.0M"
        assert format_currency(None) == "N/A"

    def test_format_ratio(self):
        assert format_ratio(2.5) == "2.50x"
        assert format_ratio(None) == "N/A"

    def test_format_score(self):
        score_str = format_score(75.0)
        assert "75" in score_str
        assert "100" in score_str

    def test_trend_arrow(self):
        assert trend_arrow("improving") == "▲"
        assert trend_arrow("deteriorating") == "▼"
        assert trend_arrow("stable") == "►"

    def test_rating_color_label(self):
        assert "STRONG BUY" in rating_color_label("STRONG BUY")
        assert "SELL" in rating_color_label("SELL")


class TestExecutiveSummary:
    def test_generates_report(self, safeharbor_analysis):
        company, result, scenario = safeharbor_analysis
        gen = ExecutiveSummaryReport()
        report = gen.generate(company, result, scenario)
        assert len(report) > 500
        assert company.name in report
        assert "RECOMMENDATION" in report
        assert "ANALYSIS PILLARS" in report

    def test_contains_key_sections(self, safeharbor_analysis):
        company, result, scenario = safeharbor_analysis
        gen = ExecutiveSummaryReport()
        report = gen.generate(company, result, scenario)
        assert "KEY THESIS" in report
        assert "SCENARIO ANALYSIS" in report
        assert "KEY FINANCIAL METRICS" in report


class TestDetailedReport:
    def test_generates_report(self, safeharbor_analysis):
        company, result, scenario = safeharbor_analysis
        gen = DetailedReport()
        report = gen.generate(company, result, scenario)
        assert len(report) > 1000
        assert "DETAILED ANALYSIS REPORT" in report
        assert "FINANCIAL HISTORY" in report

    def test_all_modules_present(self, safeharbor_analysis):
        company, result, scenario = safeharbor_analysis
        gen = DetailedReport()
        report = gen.generate(company, result, scenario)
        for module_name in result.analysis_results:
            assert module_name.upper() in report


class TestRiskDashboard:
    def test_generates_dashboard(self, safeharbor_analysis):
        _, result, _ = safeharbor_analysis
        gen = RiskDashboard()
        report = gen.generate(result)
        assert "RISK DASHBOARD" in report
        assert "COMPOSITE RISK SCORE" in report

    def test_contains_stress_tests(self, safeharbor_analysis):
        _, result, _ = safeharbor_analysis
        gen = RiskDashboard()
        report = gen.generate(result)
        assert "STRESS TEST" in report
