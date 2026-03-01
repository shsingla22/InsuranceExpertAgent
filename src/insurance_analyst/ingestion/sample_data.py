"""Sample data generator for demonstrating the analysis pipeline.

Generates realistic insurance company financial data for two fictional companies:
- SafeHarbor Insurance Group (well-run P&C insurer — likely BUY)
- StormShield Casualty Co (struggling P&C insurer — likely SELL)
"""

from __future__ import annotations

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
from insurance_analyst.models.lob import LOBData, LossTriangle


_COMPANIES = ["SAFE", "STRM"]


class SampleDataGenerator(DataSource):
    """Generates realistic sample insurance data for demonstration."""

    def list_companies(self) -> list[str]:
        return list(_COMPANIES)

    def load_company(self, company_id: str) -> InsuranceCompany:
        if company_id == "SAFE":
            return self._build_safeharbor()
        elif company_id == "STRM":
            return self._build_stormshield()
        else:
            raise ValueError(f"Unknown sample company: {company_id}. Available: {_COMPANIES}")

    # ────────────────────────────────────────────────────────────────
    # SafeHarbor Insurance Group — well-managed, diversified P&C
    # ────────────────────────────────────────────────────────────────
    def _build_safeharbor(self) -> InsuranceCompany:
        company = InsuranceCompany(
            company_id="SAFE",
            name="SafeHarbor Insurance Group",
            naic_code="12345",
            ticker="SAFE",
            company_type=CompanyType.STOCK,
            domicile_state="CT",
            country="US",
            lines_of_business=[
                LOBType.PERSONAL_AUTO, LOBType.HOMEOWNERS,
                LOBType.COMMERCIAL_PROPERTY, LOBType.GENERAL_LIABILITY,
                LOBType.WORKERS_COMPENSATION, LOBType.COMMERCIAL_MULTI_PERIL,
            ],
            am_best_rating=CreditRating.A_PLUS,
            sp_rating=CreditRating.AA_MINUS,
            year_founded=1952,
            market_cap_millions=18500.0,
            shares_outstanding_millions=320.0,
            current_stock_price=57.81,
            dividend_yield=0.022,
        )

        # 5 years of annual data (2021-2025) — steadily improving
        base_npw = [8200, 8700, 9350, 10100, 10850]
        base_npe = [7900, 8400, 9050, 9800, 10500]
        loss_ratios = [0.645, 0.632, 0.618, 0.608, 0.595]
        expense_ratios = [0.282, 0.278, 0.272, 0.268, 0.262]
        surplus_vals = [6200, 6700, 7350, 8100, 8950]

        for i, year in enumerate(range(2021, 2026)):
            npw = base_npw[i]
            npe = base_npe[i]
            lr = loss_ratios[i]
            er = expense_ratios[i]
            surplus = surplus_vals[i]

            losses_lae = round(npe * lr, 1)
            losses = round(losses_lae * 0.82, 1)
            lae = round(losses_lae - losses, 1)
            acq_cost = round(npw * er * 0.6, 1)
            gen_admin = round(npw * er * 0.4, 1)
            total_exp = round(acq_cost + gen_admin, 1)
            uw_income = round(npe - losses_lae - total_exp, 1)
            inv_income = round(surplus * 0.038 + 45 * i, 1)
            pre_tax = round(uw_income + inv_income, 1)
            net_inc = round(pre_tax * 0.79, 1)
            invested = round(surplus * 2.1, 1)

            income = IncomeStatement(
                direct_premiums_written=round(npw * 1.15, 1),
                ceded_premiums=round(npw * 0.15, 1),
                net_premiums_written=npw,
                net_premiums_earned=npe,
                net_investment_income=inv_income,
                realized_capital_gains=round(35 + i * 12, 1),
                losses_incurred=losses,
                loss_adjustment_expenses=lae,
                losses_and_lae_incurred=losses_lae,
                policy_acquisition_costs=acq_cost,
                general_administrative_expenses=gen_admin,
                total_operating_expenses=total_exp,
                underwriting_income=uw_income,
                pre_tax_operating_income=pre_tax,
                income_tax_expense=round(pre_tax * 0.21, 1),
                net_income=net_inc,
            )

            investments = InvestmentPortfolio(
                us_government_bonds=round(invested * 0.20, 1),
                state_municipal_bonds=round(invested * 0.15, 1),
                corporate_bonds=round(invested * 0.30, 1),
                mortgage_backed_securities=round(invested * 0.10, 1),
                total_bonds=round(invested * 0.75, 1),
                common_stock=round(invested * 0.10, 1),
                preferred_stock=round(invested * 0.02, 1),
                total_equities=round(invested * 0.12, 1),
                mortgage_loans=round(invested * 0.03, 1),
                alternative_investments=round(invested * 0.05, 1),
                cash_and_equivalents=round(invested * 0.05, 1),
                total_invested_assets=invested,
                average_credit_quality="AA-",
                effective_duration=4.2 - i * 0.1,
                book_yield=0.036 + i * 0.001,
                market_yield=0.034 + i * 0.0015,
                unrealized_gain_loss=round(invested * (0.01 - i * 0.003), 1),
            )

            balance = BalanceSheet(
                investments=investments,
                premiums_receivable=round(npw * 0.12, 1),
                reinsurance_recoverables=round(npw * 0.08, 1),
                loss_reserves=round(npe * 1.6, 1),
                unearned_premium_reserve=round(npw * 0.45, 1),
                debt=round(surplus * 0.15, 1),
                other_liabilities=round(surplus * 0.1, 1),
                total_liabilities=round(npe * 1.6 + npw * 0.45 + surplus * 0.25, 1),
                total_admitted_assets=round(invested + npw * 0.2 + surplus * 0.1, 1),
                policyholder_surplus=surplus,
            )

            statutory = StatutoryData(
                risk_based_capital=round(surplus / 3.8, 1),
                total_adjusted_capital=surplus,
                rbc_ratio=round(380 + i * 12, 1),
                surplus_to_policyholders=surplus,
            )

            cash_flow = CashFlowStatement(
                operating_cash_flow=round(net_inc * 1.3, 1),
                investing_cash_flow=round(-net_inc * 0.8, 1),
                financing_cash_flow=round(-net_inc * 0.3, 1),
                premiums_collected=round(npe * 1.05, 1),
                losses_paid=round(losses_lae * 0.85, 1),
                investment_income_received=inv_income,
                commissions_paid=acq_cost,
            )

            company.financials.append(FinancialPeriod(
                year=year,
                income_statement=income,
                balance_sheet=balance,
                cash_flow=cash_flow,
                statutory=statutory,
            ))

        # LOB data with loss triangles
        company.lob_data = self._safeharbor_lob_data()
        return company

    def _safeharbor_lob_data(self) -> list[LOBData]:
        lob_items = []
        for year in range(2021, 2026):
            yr_offset = year - 2021
            # Personal Auto
            lob_items.append(LOBData(
                lob=LOBType.PERSONAL_AUTO, year=year,
                direct_premiums_written=round(2800 + yr_offset * 180, 1),
                net_premiums_written=round(2650 + yr_offset * 170, 1),
                net_premiums_earned=round(2550 + yr_offset * 165, 1),
                losses_incurred=round((2550 + yr_offset * 165) * (0.65 - yr_offset * 0.008), 1),
                lae_incurred=round((2550 + yr_offset * 165) * 0.12, 1),
                total_losses_and_lae=round((2550 + yr_offset * 165) * (0.77 - yr_offset * 0.008), 1),
                loss_ratio=round(0.65 - yr_offset * 0.008, 4),
                combined_ratio=round(0.95 - yr_offset * 0.006, 4),
                policy_count=round(850000 + yr_offset * 25000),
                retention_rate=round(0.86 + yr_offset * 0.005, 3),
            ))
            # Homeowners
            lob_items.append(LOBData(
                lob=LOBType.HOMEOWNERS, year=year,
                direct_premiums_written=round(1900 + yr_offset * 140, 1),
                net_premiums_written=round(1700 + yr_offset * 125, 1),
                net_premiums_earned=round(1620 + yr_offset * 120, 1),
                losses_incurred=round((1620 + yr_offset * 120) * (0.58 - yr_offset * 0.005), 1),
                lae_incurred=round((1620 + yr_offset * 120) * 0.10, 1),
                total_losses_and_lae=round((1620 + yr_offset * 120) * (0.68 - yr_offset * 0.005), 1),
                loss_ratio=round(0.58 - yr_offset * 0.005, 4),
                combined_ratio=round(0.93 - yr_offset * 0.005, 4),
                policy_count=round(420000 + yr_offset * 15000),
                retention_rate=round(0.89 + yr_offset * 0.004, 3),
            ))
            # Commercial Property
            lob_items.append(LOBData(
                lob=LOBType.COMMERCIAL_PROPERTY, year=year,
                direct_premiums_written=round(1200 + yr_offset * 110, 1),
                net_premiums_written=round(1050 + yr_offset * 95, 1),
                net_premiums_earned=round(1000 + yr_offset * 90, 1),
                losses_incurred=round((1000 + yr_offset * 90) * (0.52 - yr_offset * 0.006), 1),
                lae_incurred=round((1000 + yr_offset * 90) * 0.09, 1),
                total_losses_and_lae=round((1000 + yr_offset * 90) * (0.61 - yr_offset * 0.006), 1),
                loss_ratio=round(0.52 - yr_offset * 0.006, 4),
                combined_ratio=round(0.88 - yr_offset * 0.005, 4),
                policy_count=round(35000 + yr_offset * 2000),
                retention_rate=round(0.90 + yr_offset * 0.003, 3),
            ))
            # General Liability
            lob_items.append(LOBData(
                lob=LOBType.GENERAL_LIABILITY, year=year,
                direct_premiums_written=round(1400 + yr_offset * 95, 1),
                net_premiums_written=round(1250 + yr_offset * 85, 1),
                net_premiums_earned=round(1200 + yr_offset * 80, 1),
                losses_incurred=round((1200 + yr_offset * 80) * (0.60 - yr_offset * 0.005), 1),
                lae_incurred=round((1200 + yr_offset * 80) * 0.13, 1),
                total_losses_and_lae=round((1200 + yr_offset * 80) * (0.73 - yr_offset * 0.005), 1),
                loss_ratio=round(0.60 - yr_offset * 0.005, 4),
                combined_ratio=round(0.95 - yr_offset * 0.004, 4),
                policy_count=round(28000 + yr_offset * 1500),
                retention_rate=round(0.87 + yr_offset * 0.004, 3),
            ))
            # Workers Compensation
            lob_items.append(LOBData(
                lob=LOBType.WORKERS_COMPENSATION, year=year,
                direct_premiums_written=round(950 + yr_offset * 70, 1),
                net_premiums_written=round(880 + yr_offset * 65, 1),
                net_premiums_earned=round(850 + yr_offset * 60, 1),
                losses_incurred=round((850 + yr_offset * 60) * (0.56 - yr_offset * 0.004), 1),
                lae_incurred=round((850 + yr_offset * 60) * 0.11, 1),
                total_losses_and_lae=round((850 + yr_offset * 60) * (0.67 - yr_offset * 0.004), 1),
                loss_ratio=round(0.56 - yr_offset * 0.004, 4),
                combined_ratio=round(0.91 - yr_offset * 0.004, 4),
                policy_count=round(22000 + yr_offset * 1200),
                retention_rate=round(0.88 + yr_offset * 0.003, 3),
            ))

        # Add loss triangle for Personal Auto
        lob_items[0].loss_triangle = LossTriangle(
            lob=LOBType.PERSONAL_AUTO,
            origin_years=[2019, 2020, 2021, 2022, 2023],
            development_periods=[12, 24, 36, 48, 60],
            cumulative_incurred=[
                [1580.0, 1720.0, 1755.0, 1762.0, 1765.0],
                [1610.0, 1745.0, 1778.0, 1785.0, None],
                [1650.0, 1790.0, 1825.0, None, None],
                [1700.0, 1840.0, None, None, None],
                [1740.0, None, None, None, None],
            ],
        )

        # Add loss triangle for General Liability (long-tail)
        lob_items[3].loss_triangle = LossTriangle(
            lob=LOBType.GENERAL_LIABILITY,
            origin_years=[2018, 2019, 2020, 2021, 2022],
            development_periods=[12, 24, 36, 48, 60, 72],
            cumulative_incurred=[
                [620.0, 780.0, 860.0, 905.0, 928.0, 935.0],
                [640.0, 810.0, 890.0, 935.0, 958.0, None],
                [660.0, 835.0, 918.0, 962.0, None, None],
                [690.0, 870.0, 952.0, None, None, None],
                [720.0, 905.0, None, None, None, None],
            ],
        )

        return lob_items

    # ────────────────────────────────────────────────────────────────
    # StormShield Casualty Co — struggling, concentrated, under-reserved
    # ────────────────────────────────────────────────────────────────
    def _build_stormshield(self) -> InsuranceCompany:
        company = InsuranceCompany(
            company_id="STRM",
            name="StormShield Casualty Co",
            naic_code="67890",
            ticker="STRM",
            company_type=CompanyType.STOCK,
            domicile_state="FL",
            country="US",
            lines_of_business=[
                LOBType.HOMEOWNERS, LOBType.COMMERCIAL_PROPERTY,
                LOBType.PERSONAL_AUTO,
            ],
            am_best_rating=CreditRating.BBB,
            sp_rating=CreditRating.BBB_MINUS,
            year_founded=1998,
            market_cap_millions=2100.0,
            shares_outstanding_millions=85.0,
            current_stock_price=24.71,
            dividend_yield=0.008,
        )

        # 5 years of annual data — deteriorating trend
        base_npw = [3200, 3350, 3100, 2950, 2800]
        base_npe = [3050, 3200, 2980, 2820, 2680]
        loss_ratios = [0.68, 0.72, 0.78, 0.82, 0.85]
        expense_ratios = [0.30, 0.31, 0.33, 0.35, 0.37]
        surplus_vals = [2400, 2350, 2100, 1850, 1620]

        for i, year in enumerate(range(2021, 2026)):
            npw = base_npw[i]
            npe = base_npe[i]
            lr = loss_ratios[i]
            er = expense_ratios[i]
            surplus = surplus_vals[i]

            losses_lae = round(npe * lr, 1)
            losses = round(losses_lae * 0.80, 1)
            lae = round(losses_lae - losses, 1)
            acq_cost = round(npw * er * 0.55, 1)
            gen_admin = round(npw * er * 0.45, 1)
            total_exp = round(acq_cost + gen_admin, 1)
            uw_income = round(npe - losses_lae - total_exp, 1)
            inv_income = round(surplus * 0.032, 1)
            pre_tax = round(uw_income + inv_income, 1)
            net_inc = round(pre_tax * 0.79, 1) if pre_tax > 0 else round(pre_tax * 0.85, 1)
            invested = round(surplus * 1.8, 1)

            income = IncomeStatement(
                direct_premiums_written=round(npw * 1.25, 1),
                ceded_premiums=round(npw * 0.25, 1),
                net_premiums_written=npw,
                net_premiums_earned=npe,
                net_investment_income=inv_income,
                realized_capital_gains=round(-15 + i * 5, 1),
                losses_incurred=losses,
                loss_adjustment_expenses=lae,
                losses_and_lae_incurred=losses_lae,
                policy_acquisition_costs=acq_cost,
                general_administrative_expenses=gen_admin,
                total_operating_expenses=total_exp,
                underwriting_income=uw_income,
                pre_tax_operating_income=pre_tax,
                income_tax_expense=round(pre_tax * 0.21, 1) if pre_tax > 0 else 0,
                net_income=net_inc,
            )

            investments = InvestmentPortfolio(
                us_government_bonds=round(invested * 0.12, 1),
                state_municipal_bonds=round(invested * 0.08, 1),
                corporate_bonds=round(invested * 0.28, 1),
                mortgage_backed_securities=round(invested * 0.15, 1),
                total_bonds=round(invested * 0.63, 1),
                common_stock=round(invested * 0.18, 1),
                preferred_stock=round(invested * 0.03, 1),
                total_equities=round(invested * 0.21, 1),
                mortgage_loans=round(invested * 0.05, 1),
                alternative_investments=round(invested * 0.06, 1),
                cash_and_equivalents=round(invested * 0.05, 1),
                total_invested_assets=invested,
                average_credit_quality="A-",
                effective_duration=5.5 + i * 0.2,
                book_yield=0.032,
                market_yield=0.029,
                unrealized_gain_loss=round(invested * (-0.02 - i * 0.008), 1),
            )

            balance = BalanceSheet(
                investments=investments,
                premiums_receivable=round(npw * 0.18, 1),
                reinsurance_recoverables=round(npw * 0.15, 1),
                loss_reserves=round(npe * 2.0 + i * 150, 1),
                unearned_premium_reserve=round(npw * 0.48, 1),
                debt=round(surplus * 0.30, 1),
                other_liabilities=round(surplus * 0.15, 1),
                total_liabilities=round(npe * 2.0 + npw * 0.48 + surplus * 0.45 + i * 150, 1),
                total_admitted_assets=round(invested + npw * 0.33 + surplus * 0.12, 1),
                policyholder_surplus=surplus,
            )

            statutory = StatutoryData(
                risk_based_capital=round(surplus / 2.8, 1),
                total_adjusted_capital=surplus,
                rbc_ratio=round(280 - i * 22, 1),
                surplus_to_policyholders=surplus,
            )

            cash_flow = CashFlowStatement(
                operating_cash_flow=round(net_inc * 0.9 if net_inc > 0 else net_inc * 1.5, 1),
                investing_cash_flow=round(-abs(net_inc) * 0.5, 1),
                financing_cash_flow=round(-abs(net_inc) * 0.2, 1),
                premiums_collected=round(npe * 0.95, 1),
                losses_paid=round(losses_lae * 0.9, 1),
                investment_income_received=inv_income,
                commissions_paid=acq_cost,
            )

            company.financials.append(FinancialPeriod(
                year=year,
                income_statement=income,
                balance_sheet=balance,
                cash_flow=cash_flow,
                statutory=statutory,
            ))

        company.lob_data = self._stormshield_lob_data()
        return company

    def _stormshield_lob_data(self) -> list[LOBData]:
        lob_items = []
        for year in range(2021, 2026):
            yr_offset = year - 2021
            # Homeowners — FL concentrated, cat-heavy
            lob_items.append(LOBData(
                lob=LOBType.HOMEOWNERS, year=year,
                direct_premiums_written=round(2100 - yr_offset * 80, 1),
                net_premiums_written=round(1700 - yr_offset * 70, 1),
                net_premiums_earned=round(1620 - yr_offset * 65, 1),
                losses_incurred=round((1620 - yr_offset * 65) * (0.70 + yr_offset * 0.025), 1),
                lae_incurred=round((1620 - yr_offset * 65) * (0.12 + yr_offset * 0.005), 1),
                total_losses_and_lae=round((1620 - yr_offset * 65) * (0.82 + yr_offset * 0.03), 1),
                loss_ratio=round(0.70 + yr_offset * 0.025, 4),
                combined_ratio=round(1.02 + yr_offset * 0.03, 4),
                policy_count=round(280000 - yr_offset * 15000),
                retention_rate=round(0.82 - yr_offset * 0.02, 3),
            ))
            # Commercial Property
            lob_items.append(LOBData(
                lob=LOBType.COMMERCIAL_PROPERTY, year=year,
                direct_premiums_written=round(850 - yr_offset * 40, 1),
                net_premiums_written=round(680 - yr_offset * 30, 1),
                net_premiums_earned=round(650 - yr_offset * 28, 1),
                losses_incurred=round((650 - yr_offset * 28) * (0.58 + yr_offset * 0.02), 1),
                lae_incurred=round((650 - yr_offset * 28) * 0.10, 1),
                total_losses_and_lae=round((650 - yr_offset * 28) * (0.68 + yr_offset * 0.02), 1),
                loss_ratio=round(0.58 + yr_offset * 0.02, 4),
                combined_ratio=round(0.96 + yr_offset * 0.025, 4),
                policy_count=round(12000 - yr_offset * 500),
                retention_rate=round(0.84 - yr_offset * 0.015, 3),
            ))
            # Personal Auto (small book)
            lob_items.append(LOBData(
                lob=LOBType.PERSONAL_AUTO, year=year,
                direct_premiums_written=round(620 - yr_offset * 20, 1),
                net_premiums_written=round(580 - yr_offset * 18, 1),
                net_premiums_earned=round(560 - yr_offset * 16, 1),
                losses_incurred=round((560 - yr_offset * 16) * (0.72 + yr_offset * 0.015), 1),
                lae_incurred=round((560 - yr_offset * 16) * 0.13, 1),
                total_losses_and_lae=round((560 - yr_offset * 16) * (0.85 + yr_offset * 0.015), 1),
                loss_ratio=round(0.72 + yr_offset * 0.015, 4),
                combined_ratio=round(1.05 + yr_offset * 0.018, 4),
                policy_count=round(95000 - yr_offset * 4000),
                retention_rate=round(0.79 - yr_offset * 0.02, 3),
            ))

        # Loss triangle for Homeowners — adverse development
        lob_items[0].loss_triangle = LossTriangle(
            lob=LOBType.HOMEOWNERS,
            origin_years=[2019, 2020, 2021, 2022, 2023],
            development_periods=[12, 24, 36, 48, 60],
            cumulative_incurred=[
                [1050.0, 1220.0, 1310.0, 1365.0, 1395.0],
                [1100.0, 1310.0, 1425.0, 1510.0, None],
                [1180.0, 1420.0, 1565.0, None, None],
                [1250.0, 1530.0, None, None, None],
                [1350.0, None, None, None, None],
            ],
        )

        return lob_items

    def load_all(self) -> list[InsuranceCompany]:
        """Convenience method to load all sample companies."""
        return [self.load_company(cid) for cid in self.list_companies()]
