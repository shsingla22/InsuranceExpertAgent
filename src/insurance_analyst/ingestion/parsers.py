"""Utility functions for parsing and validating insurance financial data."""

from __future__ import annotations

from typing import Any, Optional


def safe_divide(numerator: float, denominator: float, default: float = 0.0) -> float:
    """Safe division that returns default when denominator is zero or near-zero."""
    if abs(denominator) < 1e-10:
        return default
    return numerator / denominator


def pct_change(current: float, prior: float) -> Optional[float]:
    """Compute percentage change, returning None if prior is zero."""
    if abs(prior) < 1e-10:
        return None
    return (current - prior) / abs(prior)


def cagr(start: float, end: float, years: int) -> Optional[float]:
    """Compute compound annual growth rate."""
    if start <= 0 or end <= 0 or years <= 0:
        return None
    return (end / start) ** (1.0 / years) - 1.0


def moving_average(values: list[float], window: int = 3) -> list[Optional[float]]:
    """Compute simple moving average."""
    result: list[Optional[float]] = []
    for i in range(len(values)):
        if i < window - 1:
            result.append(None)
        else:
            avg = sum(values[i - window + 1: i + 1]) / window
            result.append(round(avg, 6))
    return result


def trend_direction(values: list[float], threshold: float = 0.02) -> str:
    """Determine if a series is improving, stable, or deteriorating.

    Uses simple linear regression slope normalized by mean.
    For ratios where lower is better (like combined ratio), caller should
    negate values before calling.
    """
    if len(values) < 2:
        return "stable"

    n = len(values)
    x_mean = (n - 1) / 2.0
    y_mean = sum(values) / n
    numerator = sum((i - x_mean) * (v - y_mean) for i, v in enumerate(values))
    denominator = sum((i - x_mean) ** 2 for i in range(n))

    if abs(denominator) < 1e-10 or abs(y_mean) < 1e-10:
        return "stable"

    slope = numerator / denominator
    normalized_slope = slope / abs(y_mean)

    if normalized_slope > threshold:
        return "improving"
    elif normalized_slope < -threshold:
        return "deteriorating"
    return "stable"


def score_metric(
    value: float,
    thresholds: dict[str, float],
    higher_is_better: bool = True,
) -> float:
    """Score a metric on 0-100 scale based on benchmark thresholds.

    Args:
        value: The metric value to score.
        thresholds: Dict with keys like 'excellent', 'good', 'adequate', 'poor'.
        higher_is_better: If True, higher values get higher scores.

    Returns:
        Score from 0 to 100.
    """
    levels = sorted(thresholds.items(), key=lambda x: x[1], reverse=higher_is_better)
    boundaries = [v for _, v in levels]
    scores = [95, 75, 55, 35]  # Midpoints for excellent/good/adequate/poor

    if len(boundaries) < 2:
        return 50.0

    for i, boundary in enumerate(boundaries):
        if higher_is_better:
            if value >= boundary:
                return min(100.0, scores[i] if i < len(scores) else 15.0)
        else:
            if value <= boundary:
                return min(100.0, scores[i] if i < len(scores) else 15.0)

    return 15.0  # Below all thresholds
