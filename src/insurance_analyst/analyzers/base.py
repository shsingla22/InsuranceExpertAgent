"""Base analyzer interface and shared result types."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Optional

from pydantic import BaseModel, Field

from insurance_analyst.models.company import InsuranceCompany
from insurance_analyst.models.enums import TrendDirection


class AnalysisResult(BaseModel):
    """Output of a single analysis module."""

    module_name: str
    score: float = Field(ge=0, le=100, description="Score on 0-100 scale")
    grade: str = Field(description="Letter grade: A/B/C/D/F")
    trend: TrendDirection = TrendDirection.STABLE
    metrics: dict[str, Any] = Field(default_factory=dict)
    commentary: list[str] = Field(default_factory=list, description="Analyst commentary bullets")
    warnings: list[str] = Field(default_factory=list, description="Red-flag warnings")

    @staticmethod
    def score_to_grade(score: float) -> str:
        if score >= 85:
            return "A"
        elif score >= 70:
            return "B"
        elif score >= 55:
            return "C"
        elif score >= 40:
            return "D"
        return "F"


class BaseAnalyzer(ABC):
    """Abstract base class for all analysis modules."""

    @property
    @abstractmethod
    def name(self) -> str:
        """Human-readable name of this analyzer."""
        ...

    @abstractmethod
    def analyze(self, company: InsuranceCompany) -> AnalysisResult:
        """Run analysis on a company and return scored result."""
        ...

    def _require_financials(self, company: InsuranceCompany, min_years: int = 1) -> list:
        """Validate that the company has enough financial data."""
        annual = [fp for fp in company.financials if fp.quarter is None]
        if len(annual) < min_years:
            raise ValueError(
                f"{self.name} requires at least {min_years} years of data, "
                f"got {len(annual)} for {company.name}"
            )
        return sorted(annual, key=lambda fp: fp.year)
