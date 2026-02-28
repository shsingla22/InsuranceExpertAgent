# Insurance Expert Analyst — Detailed System Design

## 1. Vision & Philosophy

This system models a **senior insurance industry analyst** with 20+ years of experience
who thinks in terms of combined ratios, reserve adequacy, premium sufficiency, and
policyholder behavior — not just generic financial ratios. The analyst operates at
three zoom levels:

1. **Company-wide financials** — capital adequacy, investment portfolio, overall profitability
2. **Line-of-business (LOB) analysis** — performance by product line (auto, home, life, health, commercial, reinsurance)
3. **Policy-level deep-dive** — loss development triangles, reserve adequacy, pricing discipline, lapse/persistency

The final output is a **Buy / Sell / Hold recommendation** backed by quantitative scores
and qualitative commentary, delivered in a format an institutional portfolio manager can act on.

---

## 2. Architecture Overview

```
┌──────────────────────────────────────────────────────────────────┐
│                        CLI / API Interface                       │
│                  (main.py / FastAPI optional)                     │
└──────────────┬──────────────────────────────────┬────────────────┘
               │                                  │
               ▼                                  ▼
┌──────────────────────────┐    ┌──────────────────────────────────┐
│   Data Ingestion Layer   │    │      Report Generator            │
│  ┌────────────────────┐  │    │  ┌────────────────────────────┐  │
│  │ SEC EDGAR / NAIC   │  │    │  │ Executive Summary          │  │
│  │ Financial Stmts    │  │    │  │ Detailed Analysis Report   │  │
│  │ Market Data Feeds  │  │    │  │ Risk Dashboard             │  │
│  │ Manual CSV/Excel   │  │    │  │ Recommendation Card        │  │
│  └────────────────────┘  │    │  └────────────────────────────┘  │
└──────────────┬───────────┘    └──────────────────────────────────┘
               │                                  ▲
               ▼                                  │
┌──────────────────────────────────────────────────────────────────┐
│                      Analysis Engine                             │
│                                                                  │
│  ┌─────────────────┐  ┌─────────────────┐  ┌─────────────────┐  │
│  │  Profitability   │  │  Capital &      │  │  Investment     │  │
│  │  Analyzer        │  │  Solvency       │  │  Portfolio      │  │
│  │                  │  │  Analyzer       │  │  Analyzer       │  │
│  │ • Combined Ratio │  │ • RBC Ratio     │  │ • Asset Alloc.  │  │
│  │ • Loss Ratio     │  │ • Solvency II   │  │ • Duration      │  │
│  │ • Expense Ratio  │  │ • Leverage      │  │ • Credit Risk   │  │
│  │ • Underwriting   │  │ • Reserve Adeq. │  │ • Yield Analysis│  │
│  │   Margin         │  │ • Capital Model │  │ • ALM Mismatch  │  │
│  └─────────────────┘  └─────────────────┘  └─────────────────┘  │
│                                                                  │
│  ┌─────────────────┐  ┌─────────────────┐  ┌─────────────────┐  │
│  │  Policy & LOB    │  │  Risk           │  │  Growth &       │  │
│  │  Analyzer        │  │  Assessment     │  │  Opportunity    │  │
│  │                  │  │                 │  │  Analyzer       │  │
│  │ • Loss Dev.      │  │ • Cat Exposure  │  │ • Premium Growth│  │
│  │   Triangles      │  │ • Concentration │  │ • Market Share  │  │
│  │ • Pricing Adeq.  │  │ • Reinsurance   │  │ • New Markets   │  │
│  │ • Persistency    │  │ • Regulatory    │  │ • Product Mix   │  │
│  │ • Claims Freq.   │  │ • Operational   │  │ • Distribution  │  │
│  │ • Severity Trend │  │ • Litigation    │  │ • Digital Trans. │  │
│  └─────────────────┘  └─────────────────┘  └─────────────────┘  │
│                                                                  │
│  ┌──────────────────────────────────────────────────────────────┐│
│  │              Recommendation Engine                           ││
│  │  Composite scoring → Buy / Sell / Hold + conviction level   ││
│  │  Peer comparison → relative value assessment                ││
│  │  Scenario analysis → bull / base / bear cases               ││
│  └──────────────────────────────────────────────────────────────┘│
└──────────────────────────────────────────────────────────────────┘
```

---

## 3. Data Model

### 3.1 Company Profile
```
InsuranceCompany
├── company_id (ticker / NAIC code)
├── name
├── domicile_state / country
├── lines_of_business[]          # auto, home, life, health, commercial, reinsurance
├── company_type                 # stock, mutual, reciprocal
├── am_best_rating
├── sp_rating
├── moody_rating
├── year_founded
└── market_cap (if public)
```

### 3.2 Financial Statements (Insurance-Specific)
```
FinancialData (per period)
├── period (year / quarter)
├── IncomeStatement
│   ├── net_premiums_written
│   ├── net_premiums_earned
│   ├── net_investment_income
│   ├── realized_capital_gains
│   ├── other_income
│   ├── losses_and_lae_incurred
│   ├── policy_acquisition_costs
│   ├── operating_expenses
│   ├── policyholder_dividends
│   ├── underwriting_income
│   ├── pre_tax_operating_income
│   └── net_income
├── BalanceSheet
│   ├── total_admitted_assets
│   ├── invested_assets
│   │   ├── bonds
│   │   ├── equities
│   │   ├── mortgage_loans
│   │   ├── real_estate
│   │   ├── alternatives
│   │   └── cash_equivalents
│   ├── premiums_receivable
│   ├── reinsurance_recoverables
│   ├── loss_reserves
│   ├── unearned_premium_reserve
│   ├── other_liabilities
│   ├── policyholder_surplus
│   └── total_liabilities
├── CashFlow
│   ├── operating_cash_flow
│   ├── investing_cash_flow
│   └── financing_cash_flow
└── StatutoryData (NAIC / SAP specific)
    ├── risk_based_capital
    ├── rbc_ratio
    ├── surplus_to_policyholders
    └── iris_ratios[]
```

### 3.3 Line-of-Business Breakdown
```
LOBData (per line, per period)
├── line_name
├── direct_premiums_written
├── net_premiums_written
├── net_premiums_earned
├── losses_incurred
├── lae_incurred
├── loss_ratio
├── expense_ratio
├── combined_ratio
├── policy_count
├── average_premium
├── claims_frequency
├── claims_severity
├── retention_rate
└── loss_development_triangle[][]
```

### 3.4 Loss Development Triangle
```
LossTriangle
├── origin_years[]
├── development_periods[]
├── cumulative_paid[][]
├── cumulative_incurred[][]
├── case_reserves[][]
├── ibnr_estimate[][]
├── development_factors[]
├── tail_factor
└── ultimate_loss_estimate[]
```

---

## 4. Analysis Modules — Deep Detail

### 4.1 Profitability Analyzer

**Key Metrics Computed:**
| Metric | Formula | Industry Benchmark |
|--------|---------|-------------------|
| Loss Ratio | (Losses + LAE) / Net Premiums Earned | P&C: 60-70%, Life: varies |
| Expense Ratio | (Acquisition + Operating) / Net Premiums Written | P&C: 25-30% |
| Combined Ratio | Loss Ratio + Expense Ratio | < 100% = underwriting profit |
| Operating Ratio | Combined Ratio - Net Investment Income / NPE | < 90% excellent |
| Return on Equity | Net Income / Avg Policyholder Surplus | > 10% target |
| Return on Assets | Net Income / Avg Total Assets | > 1% target |
| Investment Yield | Net Investment Income / Avg Invested Assets | Compare to benchmark |
| Underwriting Leverage | NPW / Policyholder Surplus | P&C: < 3:1 safe |

**Trend Analysis:**
- 5-year trend decomposition of combined ratio into loss vs expense components
- Accident-year vs calendar-year profitability comparison
- Prior-year reserve development impact (favorable/adverse)
- Seasonality detection in quarterly results

### 4.2 Capital & Solvency Analyzer

**Key Metrics:**
- **RBC Ratio:** Total Adjusted Capital / Authorized Control Level RBC
  - > 200% = adequately capitalized
  - 150-200% = company action level
  - 100-150% = regulatory action level
  - < 100% = authorized / mandatory control
- **Solvency Margin:** Surplus / Net Premiums Written
- **Reserve-to-Surplus Ratio:** Loss Reserves / Surplus (leverage indicator)
- **Reinsurance Leverage:** Reinsurance Recoverables / Surplus
- **Net Leverage Ratio:** (NPW + Net Reserves) / Surplus
- **Kenney Ratio:** Surplus / NPW (inverse of underwriting leverage)
- **BCAR Score Estimation:** Simulated Best's Capital Adequacy Ratio

**Stress Testing Scenarios:**
1. 1-in-100-year catastrophe event
2. 200bp interest rate shock (up and down)
3. 30% equity market decline
4. 10% adverse reserve development across all lines
5. Combined scenario (cat + market stress)

### 4.3 Investment Portfolio Analyzer

**Analysis Dimensions:**
- **Asset Allocation:** Bonds / Equities / Alternatives / Cash breakdown vs peers
- **Fixed Income Deep-Dive:**
  - Duration analysis and ALM (asset-liability matching) assessment
  - Credit quality distribution (AAA through below-investment-grade)
  - Sector concentration (government, corporate, MBS, municipal)
  - Unrealized gains/losses position
- **Yield Analysis:**
  - Book yield vs market yield gap
  - New money rate vs portfolio yield trend
  - Investment income sustainability assessment
- **Risk Metrics:**
  - Portfolio VaR (Value at Risk) estimation
  - Credit migration risk
  - Concentration by issuer/sector
  - Liquidity assessment (% marketable securities)

### 4.4 Policy & Line-of-Business Analyzer

**Policy-Level Metrics:**
- **Loss Development Triangle Analysis:**
  - Chain-ladder development factors by LOB
  - Bornhuetter-Ferguson ultimate loss estimation
  - Development factor volatility assessment
  - Reserve adequacy indicator (carried vs indicated)
  - Reserve redundancy/deficiency estimation
- **Pricing Adequacy:**
  - Rate adequacy index by LOB
  - Filed rate changes vs loss trend comparison
  - Frequency × severity trend decomposition
  - Rate-need analysis (indicated rate vs actual)
- **Portfolio Quality:**
  - Retention/persistency rates by LOB
  - New vs renewal business mix
  - Average policy size trends
  - Geographic concentration risk
  - Claims frequency and severity trends (3-5 year)

### 4.5 Risk Assessment Module

**Risk Categories & Scoring (1-10 scale):**

| Risk Category | Sub-Components |
|--------------|----------------|
| **Catastrophe Risk** | PML exposure, cat-to-surplus ratio, reinsurance adequacy, geographic concentration |
| **Reserve Risk** | Prior-year development trend, triangle volatility, reserve-to-surplus ratio, long-tail LOB exposure |
| **Credit Risk** | Reinsurance counterparty quality, investment credit quality, premium receivable aging |
| **Market/ALM Risk** | Duration mismatch, equity allocation, interest rate sensitivity, unrealized loss exposure |
| **Operational Risk** | Expense ratio trend, technology investment, claims handling efficiency |
| **Regulatory Risk** | RBC ratio trend, regulatory actions, market conduct issues, state concentration |
| **Strategic Risk** | Market share trend, product diversification, distribution dependency, management quality indicators |
| **Litigation Risk** | Asbestos/environmental exposure, class action exposure, social inflation impact |

**Composite Risk Score:** Weighted average across all categories, calibrated to industry benchiles.

### 4.6 Growth & Opportunity Analyzer

**Opportunity Assessment:**
- Premium growth rate vs industry growth (organic growth quality)
- Market share trajectory by LOB
- Geographic expansion potential (underrepresented states/regions)
- Product line expansion opportunities (coverage gaps vs peers)
- Digital transformation readiness score
- Distribution channel efficiency (direct vs agent vs broker economics)
- M&A target potential or acquirer potential
- Hard/soft market cycle positioning assessment

**Competitive Positioning:**
- Peer group definition (by size, LOB mix, geography)
- Relative combined ratio ranking
- Relative growth ranking
- Relative capital strength ranking
- Expense efficiency vs peers
- Technology/innovation assessment

---

## 5. Recommendation Engine

### 5.1 Scoring Framework

The recommendation engine produces a composite score from six weighted pillars:

```
COMPOSITE SCORE = Σ (weight_i × pillar_score_i)

Pillar Weights (default, configurable):
┌──────────────────────────┬────────┬──────────────────────────────┐
│ Pillar                   │ Weight │ Score Drivers                │
├──────────────────────────┼────────┼──────────────────────────────┤
│ Profitability            │  25%   │ CR trend, ROE, operating     │
│                          │        │ ratio, prior-year develop.   │
├──────────────────────────┼────────┼──────────────────────────────┤
│ Capital Strength         │  20%   │ RBC ratio, leverage, BCAR,   │
│                          │        │ stress test results          │
├──────────────────────────┼────────┼──────────────────────────────┤
│ Reserve Adequacy         │  20%   │ Triangle analysis, reserve   │
│                          │        │ development, carried vs      │
│                          │        │ indicated                    │
├──────────────────────────┼────────┼──────────────────────────────┤
│ Investment Quality       │  10%   │ Duration match, credit       │
│                          │        │ quality, yield sustainability│
├──────────────────────────┼────────┼──────────────────────────────┤
│ Growth & Competitive     │  15%   │ Premium growth, market share,│
│ Position                 │        │ product mix, distribution    │
├──────────────────────────┼────────┼──────────────────────────────┤
│ Risk Profile             │  10%   │ Composite risk score, cat    │
│                          │        │ exposure, concentration      │
└──────────────────────────┴────────┴──────────────────────────────┘
```

### 5.2 Recommendation Mapping

```
Score Range → Recommendation
━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  80-100     STRONG BUY    (High conviction, significant upside)
  65-79      BUY           (Favorable outlook, moderate upside)
  45-64      HOLD          (Fair value, balanced risk/reward)
  30-44      SELL          (Deteriorating fundamentals, downside risk)
   0-29      STRONG SELL   (Significant concerns, material downside)
```

### 5.3 Scenario Analysis

For each company, the engine generates three valuation scenarios:

- **Bull Case (25th percentile):** Best reasonable outcome — favorable reserve development, hard market pricing, above-trend investment returns
- **Base Case (50th percentile):** Most likely outcome — continuation of current trends with mean reversion adjustments
- **Bear Case (75th percentile):** Adverse scenario — cat losses, adverse development, soft market, investment impairments

Each scenario produces an estimated book value per share, earnings per share, and implied valuation range.

---

## 6. Report Output

### 6.1 Executive Summary (1-page)
- Company name, ticker, ratings, recommendation
- Composite score with pillar breakdown (radar chart)
- Key thesis in 3 bullet points
- Target price range (bull/base/bear)
- Top 3 risks, Top 3 catalysts

### 6.2 Detailed Analysis Report
- Full financials with 5-year trends
- Each analysis module's complete output
- Peer comparison tables
- Loss triangle exhibits
- Investment portfolio breakdown
- Scenario analysis detail

### 6.3 Risk Dashboard
- Heat map of all risk categories
- Trend arrows (improving / stable / deteriorating)
- Key risk metrics vs regulatory thresholds
- Stress test results summary

---

## 7. Project Structure

```
InsuranceExpertAgent/
├── README.md
├── DESIGN.md
├── pyproject.toml
├── requirements.txt
├── config/
│   ├── settings.yaml              # Default configuration
│   └── industry_benchmarks.yaml   # Industry benchmarks by LOB
├── src/
│   └── insurance_analyst/
│       ├── __init__.py
│       ├── main.py                # CLI entry point & orchestrator
│       ├── models/
│       │   ├── __init__.py
│       │   ├── company.py         # InsuranceCompany, FinancialData
│       │   ├── financial.py       # Income, Balance Sheet, Cash Flow
│       │   ├── lob.py             # Line of Business, Loss Triangle
│       │   └── enums.py           # Rating, LOBType, Recommendation enums
│       ├── ingestion/
│       │   ├── __init__.py
│       │   ├── base.py            # Abstract data source interface
│       │   ├── csv_loader.py      # CSV/Excel data ingestion
│       │   ├── sample_data.py     # Built-in sample data generator
│       │   └── parsers.py         # Statement parsing utilities
│       ├── analyzers/
│       │   ├── __init__.py
│       │   ├── base.py            # BaseAnalyzer abstract class
│       │   ├── profitability.py   # Combined ratio, ROE, operating metrics
│       │   ├── capital.py         # RBC, solvency, stress testing
│       │   ├── investment.py      # Portfolio analysis, ALM, yield
│       │   ├── policy.py          # Loss triangles, pricing, persistency
│       │   ├── risk.py            # Multi-category risk scoring
│       │   └── growth.py          # Growth trends, market position
│       ├── recommendation/
│       │   ├── __init__.py
│       │   ├── engine.py          # Composite scoring & recommendation
│       │   ├── peer_comparison.py # Peer group analysis
│       │   └── scenario.py        # Bull/base/bear scenario builder
│       └── reporting/
│           ├── __init__.py
│           ├── executive_summary.py
│           ├── detailed_report.py
│           ├── risk_dashboard.py
│           └── formatters.py      # Text, JSON, HTML output formatting
├── tests/
│   ├── __init__.py
│   ├── test_models.py
│   ├── test_analyzers.py
│   ├── test_recommendation.py
│   └── test_reporting.py
└── examples/
    └── sample_analysis.py         # Example usage script
```

---

## 8. Technology Choices

| Component | Choice | Rationale |
|-----------|--------|-----------|
| Language | Python 3.10+ | Data analysis ecosystem, finance community standard |
| Data Models | Pydantic v2 | Validation, serialization, schema generation |
| Numerics | NumPy + pandas | Financial computations, time series |
| CLI | Click | Professional CLI with subcommands |
| Config | PyYAML | Human-readable config files |
| Output | Rich (terminal), Jinja2 (reports) | Beautiful terminal output + templated reports |
| Testing | pytest | Standard Python testing |
| Type Checking | Type hints throughout | Code quality and IDE support |

---

## 9. Key Design Decisions

1. **Insurance-first, not finance-generic:** Every metric, benchmark, and threshold is calibrated for insurance — not generic P/E or EBITDA analysis.

2. **Statutory + GAAP dual lens:** Insurance companies report under both SAP (statutory) and GAAP. The system models both because regulators care about SAP while investors care about GAAP.

3. **Actuarial rigor in reserves:** Loss development triangles with chain-ladder and BF methods — this is what separates a real insurance analyst from a generalist.

4. **Configurable benchmarks:** All thresholds stored in YAML so different market conditions (hard vs soft) can be reflected.

5. **Modular analyzers:** Each analyzer is independent and testable. The recommendation engine composes their outputs.

6. **Sample data included:** The system ships with realistic sample data for demonstration, so users can see the full analysis pipeline without needing real data connections.
