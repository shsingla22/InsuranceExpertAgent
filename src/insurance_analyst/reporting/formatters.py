"""Formatting utilities for report output."""

from __future__ import annotations

from typing import Optional


def format_pct(value: Optional[float], decimals: int = 1) -> str:
    """Format a decimal as percentage string."""
    if value is None:
        return "N/A"
    return f"{value * 100:.{decimals}f}%"


def format_currency(value: Optional[float], prefix: str = "$", suffix: str = "M") -> str:
    """Format a number as currency in millions."""
    if value is None:
        return "N/A"
    if abs(value) >= 1000:
        return f"{prefix}{value / 1000:,.1f}B"
    return f"{prefix}{value:,.1f}{suffix}"


def format_ratio(value: Optional[float], decimals: int = 2) -> str:
    """Format a ratio value."""
    if value is None:
        return "N/A"
    return f"{value:.{decimals}f}x"


def format_score(score: float) -> str:
    """Format score with visual bar."""
    filled = int(score / 5)
    empty = 20 - filled
    bar = "█" * filled + "░" * empty
    return f"[{bar}] {score:.0f}/100"


def trend_arrow(trend: str) -> str:
    """Return arrow indicator for trend direction."""
    arrows = {
        "improving": "▲",
        "deteriorating": "▼",
        "stable": "►",
    }
    return arrows.get(trend, "►")


def rating_color_label(recommendation: str) -> str:
    """Return a formatted recommendation label."""
    labels = {
        "STRONG BUY": "★★ STRONG BUY ★★",
        "BUY": "★ BUY",
        "HOLD": "● HOLD",
        "SELL": "▽ SELL",
        "STRONG SELL": "▽▽ STRONG SELL ▽▽",
    }
    return labels.get(recommendation, recommendation)
