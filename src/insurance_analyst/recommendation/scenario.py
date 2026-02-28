"""Scenario analysis — bull, base, bear case projections."""

from __future__ import annotations

from pydantic import BaseModel, Field

from insurance_analyst.ingestion.parsers import safe_divide
from insurance_analyst.models.company import InsuranceCompany


class ScenarioCase(BaseModel):
    """Projected financials for a single scenario."""
    label: str
    probability: float = Field(description="Estimated probability as decimal")

    projected_combined_ratio: float
    projected_roe: float
    projected_npw_growth: float
    projected_net_income: float
    projected_book_value_per_share: float | None = None
    projected_eps: float | None = None
    implied_price_range: tuple[float, float] | None = None

    narrative: str = Field(description="Qualitative description of scenario")


class ScenarioResult(BaseModel):
    """Three-scenario analysis output."""
    company_id: str
    bull_case: ScenarioCase
    base_case: ScenarioCase
    bear_case: ScenarioCase
    expected_value_bvps: float | None = Field(
        default=None, description="Probability-weighted BVPS"
    )


class ScenarioAnalyzer:
    """Generates bull / base / bear projections for an insurance company."""

    def analyze(self, company: InsuranceCompany) -> ScenarioResult:
        periods = [fp for fp in company.financials if fp.quarter is None]
        if len(periods) < 2:
            raise ValueError("Need at least 2 years of annual data for scenario analysis")

        periods.sort(key=lambda fp: fp.year)
        latest = periods[-1]
        inc = latest.income_statement
        bs = latest.balance_sheet
        surplus = bs.policyholder_surplus

        # Historical averages
        crs = []
        roes = []
        growths = []
        for i, fp in enumerate(periods):
            npe = fp.income_statement.net_premiums_earned
            npw = fp.income_statement.net_premiums_written
            cr = safe_divide(
                fp.income_statement.losses_and_lae_incurred + fp.income_statement.total_operating_expenses,
                npe,
            ) if npe > 0 else 1.0
            crs.append(cr)

            if i > 0:
                prior_surplus = periods[i - 1].balance_sheet.policyholder_surplus
                avg_s = (prior_surplus + fp.balance_sheet.policyholder_surplus) / 2
            else:
                avg_s = fp.balance_sheet.policyholder_surplus
            roe = safe_divide(fp.income_statement.net_income, avg_s)
            roes.append(roe)

            if i > 0:
                prior_npw = periods[i - 1].income_statement.net_premiums_written
                g = safe_divide(npw - prior_npw, abs(prior_npw))
                growths.append(g)

        avg_cr = sum(crs) / len(crs)
        avg_roe = sum(roes) / len(roes)
        avg_growth = sum(growths) / len(growths) if growths else 0

        latest_npw = inc.net_premiums_written
        latest_npe = inc.net_premiums_earned
        shares = company.shares_outstanding_millions

        # ── Bull Case ──
        bull_cr = max(avg_cr - 0.04, min(crs) + 0.01)
        bull_growth = avg_growth + 0.03
        bull_npw = latest_npw * (1 + bull_growth)
        bull_npe = bull_npw * safe_divide(latest_npe, latest_npw, 0.96)
        bull_losses_exp = bull_npe * bull_cr
        bull_uw_income = bull_npe - bull_losses_exp
        bull_inv_income = inc.net_investment_income * 1.05
        bull_pre_tax = bull_uw_income + bull_inv_income
        bull_ni = bull_pre_tax * 0.79
        bull_roe = safe_divide(bull_ni, surplus)
        bull_surplus = surplus + bull_ni * 0.7  # Retain 70%
        bull_bvps = round(bull_surplus / shares, 2) if shares else None
        bull_eps = round(bull_ni / shares, 2) if shares else None

        bull = ScenarioCase(
            label="Bull Case",
            probability=0.25,
            projected_combined_ratio=round(bull_cr, 4),
            projected_roe=round(bull_roe, 4),
            projected_npw_growth=round(bull_growth, 4),
            projected_net_income=round(bull_ni, 1),
            projected_book_value_per_share=bull_bvps,
            projected_eps=bull_eps,
            implied_price_range=(
                round(bull_bvps * 1.2, 2) if bull_bvps else None,
                round(bull_bvps * 1.6, 2) if bull_bvps else None,
            ) if bull_bvps else None,
            narrative=(
                f"Hard market conditions sustain pricing power. Combined ratio improves to {bull_cr:.1%}. "
                f"Premium growth accelerates to {bull_growth:.1%}. Favorable reserve development and "
                f"strong investment income support ROE of {bull_roe:.1%}."
            ),
        )

        # ── Base Case ──
        base_cr = avg_cr
        base_growth = avg_growth
        base_npw = latest_npw * (1 + base_growth)
        base_npe = base_npw * safe_divide(latest_npe, latest_npw, 0.96)
        base_losses_exp = base_npe * base_cr
        base_uw_income = base_npe - base_losses_exp
        base_inv_income = inc.net_investment_income
        base_pre_tax = base_uw_income + base_inv_income
        base_ni = base_pre_tax * 0.79
        base_roe = safe_divide(base_ni, surplus)
        base_surplus = surplus + base_ni * 0.65
        base_bvps = round(base_surplus / shares, 2) if shares else None
        base_eps = round(base_ni / shares, 2) if shares else None

        base = ScenarioCase(
            label="Base Case",
            probability=0.50,
            projected_combined_ratio=round(base_cr, 4),
            projected_roe=round(base_roe, 4),
            projected_npw_growth=round(base_growth, 4),
            projected_net_income=round(base_ni, 1),
            projected_book_value_per_share=base_bvps,
            projected_eps=base_eps,
            implied_price_range=(
                round(base_bvps * 0.9, 2) if base_bvps else None,
                round(base_bvps * 1.3, 2) if base_bvps else None,
            ) if base_bvps else None,
            narrative=(
                f"Current trends continue with mean reversion. Combined ratio at {base_cr:.1%}. "
                f"Premium growth of {base_growth:.1%}. Stable investment income. "
                f"ROE of {base_roe:.1%} with modest capital accumulation."
            ),
        )

        # ── Bear Case ──
        bear_cr = max(avg_cr + 0.06, max(crs) - 0.02)
        bear_growth = min(avg_growth - 0.04, -0.02)
        bear_npw = latest_npw * (1 + bear_growth)
        bear_npe = bear_npw * safe_divide(latest_npe, latest_npw, 0.96)
        bear_losses_exp = bear_npe * bear_cr
        bear_uw_income = bear_npe - bear_losses_exp
        bear_inv_income = inc.net_investment_income * 0.85  # Lower yields / impairments
        bear_pre_tax = bear_uw_income + bear_inv_income
        bear_ni = bear_pre_tax * 0.85 if bear_pre_tax < 0 else bear_pre_tax * 0.79
        bear_roe = safe_divide(bear_ni, surplus)
        bear_surplus = surplus + bear_ni * 0.8  # Less dividend in stress
        bear_bvps = round(bear_surplus / shares, 2) if shares else None
        bear_eps = round(bear_ni / shares, 2) if shares else None

        bear = ScenarioCase(
            label="Bear Case",
            probability=0.25,
            projected_combined_ratio=round(bear_cr, 4),
            projected_roe=round(bear_roe, 4),
            projected_npw_growth=round(bear_growth, 4),
            projected_net_income=round(bear_ni, 1),
            projected_book_value_per_share=bear_bvps,
            projected_eps=bear_eps,
            implied_price_range=(
                round(bear_bvps * 0.6, 2) if bear_bvps and bear_bvps > 0 else None,
                round(bear_bvps * 0.9, 2) if bear_bvps and bear_bvps > 0 else None,
            ) if bear_bvps and bear_bvps > 0 else None,
            narrative=(
                f"Soft market, elevated cat losses, and adverse reserve development. "
                f"Combined ratio deteriorates to {bear_cr:.1%}. "
                f"Premiums decline {bear_growth:.1%}. Investment impairments reduce income. "
                f"ROE falls to {bear_roe:.1%}."
            ),
        )

        # Expected BVPS
        expected_bvps = None
        if bull_bvps is not None and base_bvps is not None and bear_bvps is not None:
            expected_bvps = round(
                bull.probability * bull_bvps
                + base.probability * base_bvps
                + bear.probability * bear_bvps,
                2,
            )

        return ScenarioResult(
            company_id=company.company_id,
            bull_case=bull,
            base_case=base,
            bear_case=bear,
            expected_value_bvps=expected_bvps,
        )
