"""Enumerations used throughout the insurance analysis system."""

from enum import Enum


class CompanyType(str, Enum):
    """Legal structure of the insurance entity."""
    STOCK = "stock"
    MUTUAL = "mutual"
    RECIPROCAL = "reciprocal"
    LLOYDS = "lloyds_syndicate"
    RRG = "risk_retention_group"


class LOBType(str, Enum):
    """Lines of business for property-casualty and life insurers."""
    # Property-Casualty lines
    PERSONAL_AUTO = "personal_auto"
    COMMERCIAL_AUTO = "commercial_auto"
    HOMEOWNERS = "homeowners"
    COMMERCIAL_PROPERTY = "commercial_property"
    GENERAL_LIABILITY = "general_liability"
    COMMERCIAL_MULTI_PERIL = "commercial_multi_peril"
    WORKERS_COMPENSATION = "workers_compensation"
    PROFESSIONAL_LIABILITY = "professional_liability"
    DIRECTORS_AND_OFFICERS = "directors_and_officers"
    MEDICAL_MALPRACTICE = "medical_malpractice"
    PRODUCT_LIABILITY = "product_liability"
    INLAND_MARINE = "inland_marine"
    OCEAN_MARINE = "ocean_marine"
    SURETY = "surety"
    FIDELITY = "fidelity"
    CYBER_LIABILITY = "cyber_liability"
    UMBRELLA_EXCESS = "umbrella_excess"
    # Life & Health lines
    TERM_LIFE = "term_life"
    WHOLE_LIFE = "whole_life"
    UNIVERSAL_LIFE = "universal_life"
    ANNUITIES = "annuities"
    GROUP_HEALTH = "group_health"
    INDIVIDUAL_HEALTH = "individual_health"
    DISABILITY = "disability"
    LONG_TERM_CARE = "long_term_care"
    # Reinsurance
    PROPERTY_REINSURANCE = "property_reinsurance"
    CASUALTY_REINSURANCE = "casualty_reinsurance"


class RatingAgency(str, Enum):
    AM_BEST = "am_best"
    SP = "s&p"
    MOODYS = "moodys"
    FITCH = "fitch"


class CreditRating(str, Enum):
    """Simplified credit rating scale (maps to all agencies)."""
    AAA = "AAA"        # Superior / Aaa
    AA_PLUS = "AA+"
    AA = "AA"          # Excellent / Aa
    AA_MINUS = "AA-"
    A_PLUS = "A+"
    A = "A"            # Good / A
    A_MINUS = "A-"
    BBB_PLUS = "BBB+"
    BBB = "BBB"        # Adequate / Baa
    BBB_MINUS = "BBB-"
    BB = "BB"          # Speculative / Ba
    B = "B"            # Vulnerable / B
    CCC = "CCC"        # Distressed
    NR = "NR"          # Not Rated


class Recommendation(str, Enum):
    STRONG_BUY = "STRONG BUY"
    BUY = "BUY"
    HOLD = "HOLD"
    SELL = "SELL"
    STRONG_SELL = "STRONG SELL"


class ConvictionLevel(str, Enum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class RiskCategory(str, Enum):
    CATASTROPHE = "catastrophe"
    RESERVE = "reserve"
    CREDIT = "credit"
    MARKET_ALM = "market_alm"
    OPERATIONAL = "operational"
    REGULATORY = "regulatory"
    STRATEGIC = "strategic"
    LITIGATION = "litigation"


class TrendDirection(str, Enum):
    IMPROVING = "improving"
    STABLE = "stable"
    DETERIORATING = "deteriorating"
