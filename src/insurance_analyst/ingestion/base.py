"""Abstract base interface for data sources."""

from __future__ import annotations

from abc import ABC, abstractmethod

from insurance_analyst.models.company import InsuranceCompany


class DataSource(ABC):
    """Abstract interface for loading insurance company data."""

    @abstractmethod
    def load_company(self, company_id: str) -> InsuranceCompany:
        """Load all available data for a single company."""
        ...

    @abstractmethod
    def list_companies(self) -> list[str]:
        """Return available company IDs."""
        ...
