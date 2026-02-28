"""Report generation — executive summary, detailed report, risk dashboard."""

from insurance_analyst.reporting.executive_summary import ExecutiveSummaryReport
from insurance_analyst.reporting.detailed_report import DetailedReport
from insurance_analyst.reporting.risk_dashboard import RiskDashboard
from insurance_analyst.reporting.formatters import format_pct, format_currency, format_ratio

__all__ = [
    "ExecutiveSummaryReport",
    "DetailedReport",
    "RiskDashboard",
    "format_pct",
    "format_currency",
    "format_ratio",
]
