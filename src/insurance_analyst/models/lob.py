"""Line-of-business and loss development triangle models."""

from __future__ import annotations

from typing import Optional
from pydantic import BaseModel, Field
import numpy as np

from insurance_analyst.models.enums import LOBType


class LossTriangle(BaseModel):
    """Loss development triangle for actuarial reserve analysis.

    Rows = accident/origin years, Columns = development periods.
    Values are cumulative incurred losses.
    """

    model_config = {"arbitrary_types_allowed": True}

    lob: LOBType
    origin_years: list[int] = Field(description="Accident years (rows)")
    development_periods: list[int] = Field(description="Development periods in months (columns), e.g. [12, 24, 36, ...]")
    cumulative_incurred: list[list[Optional[float]]] = Field(
        description="Matrix of cumulative incurred losses; None for unobserved cells"
    )
    cumulative_paid: Optional[list[list[Optional[float]]]] = Field(
        default=None, description="Matrix of cumulative paid losses"
    )

    def to_numpy(self) -> np.ndarray:
        """Convert incurred triangle to numpy array (NaN for missing)."""
        arr = np.array(self.cumulative_incurred, dtype=float)
        arr[arr == None] = np.nan  # noqa: E711
        return arr

    def compute_age_to_age_factors(self) -> list[Optional[float]]:
        """Compute volume-weighted age-to-age development factors.

        Uses the chain-ladder method: for each development period transition,
        the factor = sum(column_{j+1}) / sum(column_j) across all origin years
        where both values are observed.
        """
        triangle = self.to_numpy()
        n_cols = triangle.shape[1]
        factors: list[Optional[float]] = []

        for j in range(n_cols - 1):
            col_current = triangle[:, j]
            col_next = triangle[:, j + 1]
            mask = ~np.isnan(col_current) & ~np.isnan(col_next) & (col_current > 0)
            if mask.any():
                factor = float(np.sum(col_next[mask]) / np.sum(col_current[mask]))
                factors.append(round(factor, 4))
            else:
                factors.append(None)

        return factors

    def compute_ultimate_losses(self, tail_factor: float = 1.0) -> list[float]:
        """Project ultimate losses for each origin year using chain-ladder.

        Args:
            tail_factor: Factor applied beyond the last observed development period.

        Returns:
            List of ultimate loss estimates, one per origin year.
        """
        triangle = self.to_numpy()
        factors = self.compute_age_to_age_factors()
        n_rows, n_cols = triangle.shape
        ultimates: list[float] = []

        for i in range(n_rows):
            row = triangle[i]
            # Find last non-NaN value
            last_idx = -1
            last_val = 0.0
            for j in range(n_cols):
                if not np.isnan(row[j]):
                    last_idx = j
                    last_val = float(row[j])

            # Apply remaining development factors
            projected = last_val
            for j in range(last_idx, n_cols - 1):
                if factors[j] is not None:
                    projected *= factors[j]

            # Apply tail factor
            projected *= tail_factor
            ultimates.append(round(projected, 2))

        return ultimates

    def compute_ibnr(self, tail_factor: float = 1.0) -> list[float]:
        """Compute IBNR (Incurred But Not Reported) reserves by origin year.

        IBNR = Ultimate losses - Latest observed cumulative incurred.
        """
        triangle = self.to_numpy()
        ultimates = self.compute_ultimate_losses(tail_factor)
        ibnr: list[float] = []

        for i, ult in enumerate(ultimates):
            row = triangle[i]
            latest = float(row[~np.isnan(row)][-1]) if np.any(~np.isnan(row)) else 0.0
            ibnr.append(round(ult - latest, 2))

        return ibnr

    def development_factor_volatility(self) -> list[Optional[float]]:
        """Compute standard deviation of individual link ratios per period.

        Higher volatility = less predictable development = more reserve risk.
        """
        triangle = self.to_numpy()
        n_cols = triangle.shape[1]
        volatilities: list[Optional[float]] = []

        for j in range(n_cols - 1):
            ratios = []
            for i in range(triangle.shape[0]):
                curr = triangle[i, j]
                nxt = triangle[i, j + 1]
                if not np.isnan(curr) and not np.isnan(nxt) and curr > 0:
                    ratios.append(nxt / curr)
            if len(ratios) >= 2:
                volatilities.append(round(float(np.std(ratios, ddof=1)), 4))
            else:
                volatilities.append(None)

        return volatilities


class LOBData(BaseModel):
    """Financial data for a single line of business in a single period."""

    lob: LOBType
    year: int
    quarter: Optional[int] = None

    # Premium data
    direct_premiums_written: float
    ceded_premiums: float = 0.0
    net_premiums_written: float = 0.0
    net_premiums_earned: float = 0.0

    # Loss data
    losses_incurred: float = 0.0
    lae_incurred: float = 0.0
    total_losses_and_lae: float = 0.0

    # Ratios
    loss_ratio: Optional[float] = None
    expense_ratio: Optional[float] = None
    combined_ratio: Optional[float] = None

    # Policy metrics
    policy_count: Optional[int] = None
    average_premium: Optional[float] = None
    claims_frequency: Optional[float] = Field(default=None, description="Claims per 100 policies")
    claims_severity: Optional[float] = Field(default=None, description="Average cost per claim")
    retention_rate: Optional[float] = Field(default=None, description="Policy renewal rate as decimal")

    # Loss triangle reference
    loss_triangle: Optional[LossTriangle] = None

    def compute_ratios(self, acquisition_and_expense: float = 0.0) -> None:
        """Compute loss, expense, and combined ratios in-place."""
        if self.net_premiums_earned and self.net_premiums_earned > 0:
            self.loss_ratio = round(self.total_losses_and_lae / self.net_premiums_earned, 4)
        if self.net_premiums_written and self.net_premiums_written > 0 and acquisition_and_expense > 0:
            self.expense_ratio = round(acquisition_and_expense / self.net_premiums_written, 4)
        if self.loss_ratio is not None and self.expense_ratio is not None:
            self.combined_ratio = round(self.loss_ratio + self.expense_ratio, 4)
