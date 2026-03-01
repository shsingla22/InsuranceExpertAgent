"""CSV / Excel data loader for insurance financial data."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

import pandas as pd

from insurance_analyst.ingestion.base import DataSource
from insurance_analyst.models.company import InsuranceCompany
from insurance_analyst.models.enums import CompanyType, CreditRating, LOBType
from insurance_analyst.models.financial import (
    BalanceSheet,
    CashFlowStatement,
    FinancialPeriod,
    IncomeStatement,
    InvestmentPortfolio,
    StatutoryData,
)
from insurance_analyst.models.lob import LOBData


class CSVLoader(DataSource):
    """Load insurance company data from CSV files.

    Expected directory layout:
        data_dir/
            companies.csv          # Company profiles
            financials.csv         # Period-level financial data
            lob_data.csv           # Line-of-business breakdown
            investments.csv        # Investment portfolio detail
    """

    def __init__(self, data_dir: str | Path) -> None:
        self.data_dir = Path(data_dir)

    def list_companies(self) -> list[str]:
        path = self.data_dir / "companies.csv"
        if not path.exists():
            return []
        df = pd.read_csv(path)
        return df["company_id"].tolist()

    def load_company(self, company_id: str) -> InsuranceCompany:
        profile = self._load_profile(company_id)
        profile.financials = self._load_financials(company_id)
        profile.lob_data = self._load_lob_data(company_id)
        return profile

    def _load_profile(self, company_id: str) -> InsuranceCompany:
        path = self.data_dir / "companies.csv"
        df = pd.read_csv(path)
        row = df[df["company_id"] == company_id].iloc[0]

        lob_list = []
        if pd.notna(row.get("lines_of_business", None)):
            for lob_str in str(row["lines_of_business"]).split(";"):
                lob_str = lob_str.strip()
                try:
                    lob_list.append(LOBType(lob_str))
                except ValueError:
                    pass

        return InsuranceCompany(
            company_id=company_id,
            name=row["name"],
            naic_code=row.get("naic_code"),
            ticker=row.get("ticker"),
            company_type=CompanyType(row.get("company_type", "stock")),
            domicile_state=row.get("domicile_state"),
            lines_of_business=lob_list,
            am_best_rating=self._parse_rating(row.get("am_best_rating")),
            sp_rating=self._parse_rating(row.get("sp_rating")),
            year_founded=int(row["year_founded"]) if pd.notna(row.get("year_founded")) else None,
            market_cap_millions=float(row["market_cap_millions"]) if pd.notna(row.get("market_cap_millions")) else None,
            shares_outstanding_millions=float(row["shares_outstanding_millions"]) if pd.notna(row.get("shares_outstanding_millions")) else None,
            current_stock_price=float(row["current_stock_price"]) if pd.notna(row.get("current_stock_price")) else None,
        )

    def _load_financials(self, company_id: str) -> list[FinancialPeriod]:
        path = self.data_dir / "financials.csv"
        if not path.exists():
            return []

        df = pd.read_csv(path)
        df = df[df["company_id"] == company_id].sort_values("year")
        periods = []

        for _, row in df.iterrows():
            investments = InvestmentPortfolio(
                total_bonds=self._f(row, "total_bonds"),
                corporate_bonds=self._f(row, "corporate_bonds"),
                total_equities=self._f(row, "total_equities"),
                cash_and_equivalents=self._f(row, "cash_and_equivalents"),
                total_invested_assets=self._f(row, "total_invested_assets"),
                book_yield=self._f(row, "book_yield"),
                effective_duration=self._f(row, "effective_duration"),
                unrealized_gain_loss=self._f(row, "unrealized_gain_loss"),
            )

            income = IncomeStatement(
                direct_premiums_written=self._f(row, "direct_premiums_written"),
                ceded_premiums=self._f(row, "ceded_premiums"),
                net_premiums_written=self._f(row, "net_premiums_written"),
                net_premiums_earned=self._f(row, "net_premiums_earned"),
                net_investment_income=self._f(row, "net_investment_income"),
                realized_capital_gains=self._f(row, "realized_capital_gains"),
                losses_incurred=self._f(row, "losses_incurred"),
                loss_adjustment_expenses=self._f(row, "loss_adjustment_expenses"),
                losses_and_lae_incurred=self._f(row, "losses_and_lae_incurred"),
                policy_acquisition_costs=self._f(row, "policy_acquisition_costs"),
                general_administrative_expenses=self._f(row, "general_administrative_expenses"),
                total_operating_expenses=self._f(row, "total_operating_expenses"),
                underwriting_income=self._f(row, "underwriting_income"),
                pre_tax_operating_income=self._f(row, "pre_tax_operating_income"),
                net_income=self._f(row, "net_income"),
            )

            balance = BalanceSheet(
                investments=investments,
                premiums_receivable=self._f(row, "premiums_receivable"),
                reinsurance_recoverables=self._f(row, "reinsurance_recoverables"),
                loss_reserves=self._f(row, "loss_reserves"),
                unearned_premium_reserve=self._f(row, "unearned_premium_reserve"),
                total_liabilities=self._f(row, "total_liabilities"),
                total_admitted_assets=self._f(row, "total_admitted_assets"),
                policyholder_surplus=self._f(row, "policyholder_surplus"),
                debt=self._f(row, "debt"),
            )

            statutory = None
            if pd.notna(row.get("rbc_ratio")):
                statutory = StatutoryData(
                    risk_based_capital=self._f(row, "risk_based_capital"),
                    total_adjusted_capital=self._f(row, "total_adjusted_capital"),
                    rbc_ratio=self._f(row, "rbc_ratio"),
                    surplus_to_policyholders=self._f(row, "surplus_to_policyholders"),
                )

            quarter = int(row["quarter"]) if pd.notna(row.get("quarter")) else None
            periods.append(FinancialPeriod(
                year=int(row["year"]),
                quarter=quarter,
                income_statement=income,
                balance_sheet=balance,
                statutory=statutory,
            ))

        return periods

    def _load_lob_data(self, company_id: str) -> list[LOBData]:
        path = self.data_dir / "lob_data.csv"
        if not path.exists():
            return []

        df = pd.read_csv(path)
        df = df[df["company_id"] == company_id]
        items = []

        for _, row in df.iterrows():
            try:
                lob = LOBType(row["lob"])
            except ValueError:
                continue

            items.append(LOBData(
                lob=lob,
                year=int(row["year"]),
                direct_premiums_written=self._f(row, "direct_premiums_written"),
                net_premiums_written=self._f(row, "net_premiums_written"),
                net_premiums_earned=self._f(row, "net_premiums_earned"),
                losses_incurred=self._f(row, "losses_incurred"),
                lae_incurred=self._f(row, "lae_incurred"),
                total_losses_and_lae=self._f(row, "total_losses_and_lae"),
                loss_ratio=self._f(row, "loss_ratio"),
                combined_ratio=self._f(row, "combined_ratio"),
                policy_count=int(row["policy_count"]) if pd.notna(row.get("policy_count")) else None,
                retention_rate=self._f(row, "retention_rate"),
            ))

        return items

    @staticmethod
    def _f(row, col: str, default: float = 0.0) -> float:
        val = row.get(col)
        if val is None or (isinstance(val, float) and pd.isna(val)):
            return default
        return float(val)

    @staticmethod
    def _parse_rating(val) -> Optional[CreditRating]:
        if val is None or (isinstance(val, float) and pd.isna(val)):
            return None
        try:
            return CreditRating(str(val).strip())
        except ValueError:
            return None
