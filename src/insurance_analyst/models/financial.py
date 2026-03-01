"""Financial statement models for insurance companies.

These models capture insurance-specific financial data under both
Statutory Accounting Principles (SAP) and GAAP reporting frameworks.
"""

from __future__ import annotations

from typing import Optional
from pydantic import BaseModel, Field


class IncomeStatement(BaseModel):
    """Insurance company income statement — statutory / GAAP hybrid."""

    # Premium revenue
    direct_premiums_written: float = Field(description="Gross premiums before cessions")
    ceded_premiums: float = Field(default=0.0, description="Premiums ceded to reinsurers")
    net_premiums_written: float = Field(description="DPW minus ceded premiums")
    net_premiums_earned: float = Field(description="Earned portion of NPW")

    # Investment revenue
    net_investment_income: float = Field(default=0.0, description="Interest, dividends, rental income")
    realized_capital_gains: float = Field(default=0.0, description="Gains/losses on sold securities")
    unrealized_capital_gains: float = Field(default=0.0, description="Mark-to-market (GAAP only)")
    other_income: float = Field(default=0.0)

    # Losses
    losses_incurred: float = Field(description="Net losses incurred")
    loss_adjustment_expenses: float = Field(description="Defense and cost containment + adjusting expenses")
    losses_and_lae_incurred: float = Field(description="Total losses + LAE")

    # Expenses
    policy_acquisition_costs: float = Field(description="Commissions, underwriting expenses")
    general_administrative_expenses: float = Field(default=0.0)
    other_underwriting_expenses: float = Field(default=0.0)
    total_operating_expenses: float = Field(description="All underwriting expenses combined")
    policyholder_dividends: float = Field(default=0.0)

    # Bottom line
    underwriting_income: float = Field(description="NPE - Losses - Expenses")
    pre_tax_operating_income: float = Field(description="UW income + investment income")
    income_tax_expense: float = Field(default=0.0)
    net_income: float = Field(description="After-tax bottom line")


class InvestmentPortfolio(BaseModel):
    """Breakdown of invested assets by category."""

    us_government_bonds: float = Field(default=0.0)
    state_municipal_bonds: float = Field(default=0.0)
    corporate_bonds: float = Field(default=0.0)
    mortgage_backed_securities: float = Field(default=0.0)
    total_bonds: float = Field(description="All fixed-income securities")

    preferred_stock: float = Field(default=0.0)
    common_stock: float = Field(default=0.0)
    total_equities: float = Field(default=0.0)

    mortgage_loans: float = Field(default=0.0)
    real_estate: float = Field(default=0.0)
    alternative_investments: float = Field(default=0.0)
    short_term_investments: float = Field(default=0.0)
    cash_and_equivalents: float = Field(default=0.0)

    total_invested_assets: float = Field(description="Sum of all investment categories")

    # Quality and duration metrics
    average_credit_quality: Optional[str] = Field(default=None, description="Weighted average credit rating")
    effective_duration: Optional[float] = Field(default=None, description="Portfolio duration in years")
    book_yield: Optional[float] = Field(default=None, description="Book yield as decimal (e.g. 0.035)")
    market_yield: Optional[float] = Field(default=None, description="Market yield as decimal")
    unrealized_gain_loss: float = Field(default=0.0, description="Net unrealized gain/loss position")


class BalanceSheet(BaseModel):
    """Insurance company balance sheet — statutory / GAAP hybrid."""

    # Assets
    investments: InvestmentPortfolio
    premiums_receivable: float = Field(default=0.0)
    reinsurance_recoverables: float = Field(default=0.0, description="Amounts due from reinsurers")
    deferred_acquisition_costs: float = Field(default=0.0, description="GAAP only — DAC asset")
    goodwill_and_intangibles: float = Field(default=0.0)
    other_assets: float = Field(default=0.0)
    total_admitted_assets: float = Field(description="Total admitted assets (SAP) or total assets (GAAP)")

    # Liabilities
    loss_reserves: float = Field(description="Loss and LAE reserves (case + IBNR)")
    unearned_premium_reserve: float = Field(description="Premiums collected but not yet earned")
    debt: float = Field(default=0.0, description="Long-term debt / surplus notes")
    other_liabilities: float = Field(default=0.0)
    total_liabilities: float = Field(description="Sum of all liabilities")

    # Equity / Surplus
    policyholder_surplus: float = Field(description="Surplus as regards policyholders (SAP) or equity (GAAP)")
    retained_earnings: float = Field(default=0.0, description="GAAP accumulated earnings")


class CashFlowStatement(BaseModel):
    """Cash flow statement."""
    operating_cash_flow: float
    investing_cash_flow: float
    financing_cash_flow: float
    net_change_in_cash: float = Field(default=0.0)

    # Insurance-specific detail
    premiums_collected: float = Field(default=0.0)
    losses_paid: float = Field(default=0.0)
    investment_income_received: float = Field(default=0.0)
    commissions_paid: float = Field(default=0.0)


class StatutoryData(BaseModel):
    """NAIC statutory accounting specific data points."""

    risk_based_capital: float = Field(description="Total RBC requirement")
    total_adjusted_capital: float = Field(description="TAC available to cover RBC")
    rbc_ratio: float = Field(description="TAC / Authorized Control Level RBC (as percentage)")
    surplus_to_policyholders: float = Field(description="Statutory surplus")

    # IRIS ratios (Insurance Regulatory Information System)
    iris_gross_premium_to_surplus: Optional[float] = Field(default=None)
    iris_net_premium_to_surplus: Optional[float] = Field(default=None)
    iris_change_in_net_writings: Optional[float] = Field(default=None)
    iris_surplus_aid_to_surplus: Optional[float] = Field(default=None)
    iris_two_year_overall_operating: Optional[float] = Field(default=None)
    iris_investment_yield: Optional[float] = Field(default=None)
    iris_change_in_surplus: Optional[float] = Field(default=None)
    iris_liabilities_to_liquid_assets: Optional[float] = Field(default=None)
    iris_agents_balances_to_surplus: Optional[float] = Field(default=None)
    iris_one_year_reserve_development: Optional[float] = Field(default=None)
    iris_two_year_reserve_development: Optional[float] = Field(default=None)
    iris_estimated_current_reserve_deficiency: Optional[float] = Field(default=None)


class FinancialPeriod(BaseModel):
    """All financial data for a single reporting period."""

    year: int
    quarter: Optional[int] = Field(default=None, description="None = annual, 1-4 = quarterly")
    income_statement: IncomeStatement
    balance_sheet: BalanceSheet
    cash_flow: Optional[CashFlowStatement] = None
    statutory: Optional[StatutoryData] = None

    @property
    def period_label(self) -> str:
        if self.quarter:
            return f"{self.year}-Q{self.quarter}"
        return str(self.year)
