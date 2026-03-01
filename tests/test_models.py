"""Tests for data models."""

import numpy as np
import pytest

from insurance_analyst.models.enums import (
    CompanyType, CreditRating, LOBType, Recommendation, TrendDirection,
)
from insurance_analyst.models.financial import (
    BalanceSheet, FinancialPeriod, IncomeStatement, InvestmentPortfolio,
)
from insurance_analyst.models.lob import LOBData, LossTriangle
from insurance_analyst.models.company import InsuranceCompany


class TestLossTriangle:
    """Tests for loss development triangle computations."""

    @pytest.fixture
    def sample_triangle(self):
        return LossTriangle(
            lob=LOBType.PERSONAL_AUTO,
            origin_years=[2020, 2021, 2022, 2023],
            development_periods=[12, 24, 36, 48],
            cumulative_incurred=[
                [1000.0, 1100.0, 1130.0, 1140.0],
                [1050.0, 1155.0, 1190.0, None],
                [1100.0, 1215.0, None, None],
                [1150.0, None, None, None],
            ],
        )

    def test_to_numpy(self, sample_triangle):
        arr = sample_triangle.to_numpy()
        assert arr.shape == (4, 4)
        assert arr[0, 0] == 1000.0
        assert np.isnan(arr[3, 1])

    def test_age_to_age_factors(self, sample_triangle):
        factors = sample_triangle.compute_age_to_age_factors()
        assert len(factors) == 3
        # First factor: (1100+1155+1215) / (1000+1050+1100) = 3470/3150 ≈ 1.1016
        assert factors[0] is not None
        assert 1.09 < factors[0] < 1.12

    def test_ultimate_losses(self, sample_triangle):
        ultimates = sample_triangle.compute_ultimate_losses(tail_factor=1.01)
        assert len(ultimates) == 4
        # First year should be very close to latest value × tail
        assert ultimates[0] == pytest.approx(1140.0 * 1.01, rel=0.01)

    def test_ibnr(self, sample_triangle):
        ibnr = sample_triangle.compute_ibnr(tail_factor=1.0)
        assert len(ibnr) == 4
        # First year: fully developed, IBNR should be ~0
        assert ibnr[0] == pytest.approx(0, abs=5)
        # Later years: should have positive IBNR
        assert ibnr[3] > 0

    def test_volatility(self, sample_triangle):
        vol = sample_triangle.development_factor_volatility()
        assert len(vol) == 3
        # Volatility should be non-negative where computable
        for v in vol:
            if v is not None:
                assert v >= 0


class TestLOBData:
    def test_compute_ratios(self):
        lob = LOBData(
            lob=LOBType.PERSONAL_AUTO,
            year=2024,
            direct_premiums_written=1000.0,
            net_premiums_written=900.0,
            net_premiums_earned=850.0,
            losses_incurred=500.0,
            lae_incurred=60.0,
            total_losses_and_lae=560.0,
        )
        lob.compute_ratios(acquisition_and_expense=250.0)
        assert lob.loss_ratio == pytest.approx(560.0 / 850.0, rel=0.001)
        assert lob.expense_ratio == pytest.approx(250.0 / 900.0, rel=0.001)
        assert lob.combined_ratio == pytest.approx(lob.loss_ratio + lob.expense_ratio, rel=0.001)


class TestInsuranceCompany:
    @pytest.fixture
    def sample_company(self):
        inv = InvestmentPortfolio(
            total_bonds=5000, total_equities=800,
            cash_and_equivalents=200, total_invested_assets=6000,
        )
        bs = BalanceSheet(
            investments=inv, loss_reserves=4000, unearned_premium_reserve=1500,
            total_liabilities=6500, total_admitted_assets=10000,
            policyholder_surplus=3500,
        )
        inc = IncomeStatement(
            direct_premiums_written=5000, net_premiums_written=4200,
            net_premiums_earned=4000, net_investment_income=200,
            losses_incurred=2400, loss_adjustment_expenses=400,
            losses_and_lae_incurred=2800, policy_acquisition_costs=800,
            total_operating_expenses=1200, underwriting_income=0,
            pre_tax_operating_income=200, net_income=160,
        )
        fp = FinancialPeriod(year=2024, income_statement=inc, balance_sheet=bs)
        return InsuranceCompany(
            company_id="TEST",
            name="Test Insurance Co",
            financials=[fp],
            shares_outstanding_millions=100.0,
            current_stock_price=40.0,
        )

    def test_latest_financials(self, sample_company):
        latest = sample_company.latest_financials()
        assert latest is not None
        assert latest.year == 2024

    def test_book_value_per_share(self, sample_company):
        bvps = sample_company.book_value_per_share
        assert bvps == 35.0  # 3500 / 100

    def test_price_to_book(self, sample_company):
        ptb = sample_company.price_to_book
        assert ptb == pytest.approx(40.0 / 35.0, rel=0.01)

    def test_years_available(self, sample_company):
        years = sample_company.years_available()
        assert years == [2024]


class TestFinancialPeriod:
    def test_period_label_annual(self):
        inv = InvestmentPortfolio(total_bonds=0, total_invested_assets=0)
        bs = BalanceSheet(
            investments=inv, loss_reserves=0, unearned_premium_reserve=0,
            total_liabilities=0, total_admitted_assets=0, policyholder_surplus=0,
        )
        inc = IncomeStatement(
            direct_premiums_written=0, net_premiums_written=0, net_premiums_earned=0,
            losses_incurred=0, loss_adjustment_expenses=0, losses_and_lae_incurred=0,
            policy_acquisition_costs=0, total_operating_expenses=0,
            underwriting_income=0, pre_tax_operating_income=0, net_income=0,
        )
        fp = FinancialPeriod(year=2024, income_statement=inc, balance_sheet=bs)
        assert fp.period_label == "2024"

    def test_period_label_quarterly(self):
        inv = InvestmentPortfolio(total_bonds=0, total_invested_assets=0)
        bs = BalanceSheet(
            investments=inv, loss_reserves=0, unearned_premium_reserve=0,
            total_liabilities=0, total_admitted_assets=0, policyholder_surplus=0,
        )
        inc = IncomeStatement(
            direct_premiums_written=0, net_premiums_written=0, net_premiums_earned=0,
            losses_incurred=0, loss_adjustment_expenses=0, losses_and_lae_incurred=0,
            policy_acquisition_costs=0, total_operating_expenses=0,
            underwriting_income=0, pre_tax_operating_income=0, net_income=0,
        )
        fp = FinancialPeriod(year=2024, quarter=3, income_statement=inc, balance_sheet=bs)
        assert fp.period_label == "2024-Q3"
