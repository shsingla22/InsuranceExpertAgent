"""Insurance company model — the top-level entity for analysis."""

from __future__ import annotations

from typing import Optional
from pydantic import BaseModel, Field

from insurance_analyst.models.enums import CompanyType, CreditRating, LOBType
from insurance_analyst.models.financial import FinancialPeriod
from insurance_analyst.models.lob import LOBData


class InsuranceCompany(BaseModel):
    """Complete data model for an insurance company under analysis."""

    # Identification
    company_id: str = Field(description="Ticker symbol or NAIC code")
    name: str
    naic_code: Optional[str] = None
    ticker: Optional[str] = None

    # Classification
    company_type: CompanyType = CompanyType.STOCK
    domicile_state: Optional[str] = None
    country: str = "US"
    lines_of_business: list[LOBType] = Field(default_factory=list)

    # Ratings
    am_best_rating: Optional[CreditRating] = None
    sp_rating: Optional[CreditRating] = None
    moodys_rating: Optional[CreditRating] = None
    fitch_rating: Optional[CreditRating] = None

    # Market data
    year_founded: Optional[int] = None
    market_cap_millions: Optional[float] = None
    shares_outstanding_millions: Optional[float] = None
    current_stock_price: Optional[float] = None
    dividend_yield: Optional[float] = None

    # Financial history
    financials: list[FinancialPeriod] = Field(
        default_factory=list,
        description="Historical financial periods, ordered oldest to newest",
    )

    # Line-of-business detail
    lob_data: list[LOBData] = Field(
        default_factory=list,
        description="Per-LOB financial data across periods",
    )

    def latest_financials(self) -> Optional[FinancialPeriod]:
        """Return the most recent financial period."""
        return self.financials[-1] if self.financials else None

    def financials_for_year(self, year: int) -> Optional[FinancialPeriod]:
        """Return annual financial period for a given year."""
        for fp in self.financials:
            if fp.year == year and fp.quarter is None:
                return fp
        return None

    def lob_for_year(self, year: int) -> list[LOBData]:
        """Return all LOB data for a given year."""
        return [lob for lob in self.lob_data if lob.year == year and lob.quarter is None]

    def years_available(self) -> list[int]:
        """Return sorted list of years with annual data."""
        return sorted({fp.year for fp in self.financials if fp.quarter is None})

    @property
    def book_value_per_share(self) -> Optional[float]:
        """Compute BVPS from latest surplus and shares outstanding."""
        latest = self.latest_financials()
        if latest and self.shares_outstanding_millions:
            surplus = latest.balance_sheet.policyholder_surplus
            return round(surplus / self.shares_outstanding_millions, 2)
        return None

    @property
    def price_to_book(self) -> Optional[float]:
        """Compute P/B ratio."""
        bvps = self.book_value_per_share
        if bvps and self.current_stock_price and bvps > 0:
            return round(self.current_stock_price / bvps, 2)
        return None
