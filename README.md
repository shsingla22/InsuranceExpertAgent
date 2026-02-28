# Insurance Expert Analyst

A deep insurance company financial analysis tool that operates at the policy level,
assesses risk and opportunity with actuarial rigor, and generates
**Buy / Sell / Hold** recommendations backed by quantitative scoring.

## What It Does

This tool models a **senior insurance industry analyst** who analyzes companies across
three zoom levels:

1. **Company-wide financials** — capital adequacy, investment portfolio, overall profitability
2. **Line-of-business analysis** — performance by product line (auto, home, commercial, etc.)
3. **Policy-level deep-dive** — loss development triangles, reserve adequacy, pricing discipline

### Analysis Pillars

| Pillar | Weight | What It Measures |
|--------|--------|-----------------|
| Profitability | 25% | Combined ratio, ROE, operating ratio, expense efficiency |
| Capital & Solvency | 20% | RBC ratio, leverage, stress testing (5 scenarios) |
| Reserve Adequacy | 20% | Loss triangles, chain-ladder analysis, IBNR estimation |
| Investment Portfolio | 10% | Asset allocation, ALM, duration, credit quality, yield |
| Growth & Opportunity | 15% | Premium growth, market position, valuation |
| Risk Assessment | 10% | 8-category risk scoring (cat, reserve, credit, market, operational, regulatory, strategic, litigation) |

### Output

- **Executive Summary** — one-page recommendation card with score, thesis, and scenario analysis
- **Risk Dashboard** — heat map of all risk categories with stress test results
- **Detailed Report** — full financial history, module-by-module analysis, peer comparison
- **JSON output** — machine-readable analysis data

## Quick Start

```bash
# Install
pip install -e .

# Run demo with sample data (two fictional insurance companies)
insurance-analyst demo

# Analyze a single company
insurance-analyst analyze SAFE --sample --report summary
insurance-analyst analyze STRM --sample --report all

# Peer comparison
insurance-analyst compare --sample

# JSON output for programmatic use
insurance-analyst analyze SAFE --sample --json-output
```

## Sample Companies

The tool ships with two realistic sample companies for demonstration:

- **SafeHarbor Insurance Group (SAFE)** — well-managed, diversified P&C insurer based in CT.
  AM Best A+, improving combined ratios, strong capitalization. Expected: **BUY**

- **StormShield Casualty Co (STRM)** — struggling, Florida-concentrated P&C insurer.
  AM Best BBB, deteriorating combined ratios, eroding capital. Expected: **SELL**

## Using Your Own Data

Place CSV files in a data directory:

```
data/
  companies.csv      # Company profiles
  financials.csv     # Period-level financials
  lob_data.csv       # Line-of-business breakdowns
```

Then run:
```bash
insurance-analyst analyze TICKER --data-dir ./data --report all
```

## Project Structure

```
src/insurance_analyst/
  models/          # Pydantic data models (company, financials, LOB, loss triangles)
  ingestion/       # Data loading (CSV, sample data generator)
  analyzers/       # Six analysis modules (profitability, capital, investment, policy, risk, growth)
  recommendation/  # Composite scoring engine, peer comparison, scenario analysis
  reporting/       # Report generators (executive summary, detailed, risk dashboard)
  main.py          # CLI entry point
```

## Running Tests

```bash
pip install -e ".[dev]"
pytest tests/ -v
```
