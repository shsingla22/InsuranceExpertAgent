"""Showboat demo document generator.

Integrates with Simon Willison's Showboat tool to produce executable,
verifiable demo documents that prove the Insurance Expert Analyst's
capabilities through live command execution and captured output.

Showboat creates markdown documents that mix commentary, executable code
blocks, and captured output — serving as both readable documentation and
reproducible proof of work.

Reference: https://simonwillison.net/2026/Feb/10/showboat-and-rodney/
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path
from typing import Optional

from insurance_analyst.models.company import InsuranceCompany
from insurance_analyst.recommendation.engine import RecommendationResult


def _find_showboat() -> str:
    """Locate the showboat binary, preferring direct path then uvx fallback."""
    path = shutil.which("showboat")
    if path:
        return path
    # Try uvx as a runner
    uvx = shutil.which("uvx")
    if uvx:
        return f"{uvx} showboat"
    raise RuntimeError(
        "Showboat is not installed. Install with: pip install showboat  "
        "or run via: uvx showboat --help\n"
        "See: https://simonwillison.net/2026/Feb/10/showboat-and-rodney/"
    )


def _run_showboat(args: list[str], workdir: Optional[str] = None) -> subprocess.CompletedProcess:
    """Execute a showboat command."""
    showboat = _find_showboat()
    # Build command: showboat [--workdir dir] <subcommand> <args...>
    # When using 'uvx showboat', split into base parts first
    base_parts = showboat.split()
    if workdir:
        cmd_parts = base_parts + ["--workdir", workdir] + args
    else:
        cmd_parts = base_parts + args
    return subprocess.run(
        cmd_parts,
        capture_output=True,
        text=True,
        timeout=60,
    )


class ShowboatDemoGenerator:
    """Generate Showboat demo documents for insurance analysis results.

    Creates a markdown document using Showboat's CLI that demonstrates
    the Insurance Expert Analyst in action — running real commands,
    capturing their output, and adding analyst commentary.
    """

    def __init__(self, workdir: Optional[str] = None):
        self.workdir = workdir or str(Path.cwd())

    def generate_analysis_demo(
        self,
        output_file: str,
        company_ids: list[str],
        use_sample: bool = True,
        data_dir: Optional[str] = None,
    ) -> str:
        """Generate a complete Showboat demo document for insurance analysis.

        Args:
            output_file: Path to the output markdown file.
            company_ids: List of company IDs to analyze.
            use_sample: Whether to use built-in sample data.
            data_dir: Path to CSV data directory (if not using sample).

        Returns:
            Path to the generated demo document.
        """
        demo_path = str(Path(output_file).resolve())
        data_flag = "--sample" if use_sample else f"--data-dir {data_dir}"

        # Initialize the document
        self._init(demo_path, "Insurance Expert Analyst — Analysis Demo")

        # Introduction
        self._note(demo_path,
            "This document demonstrates the Insurance Expert Analyst performing "
            "deep financial analysis of insurance companies. Each command below "
            "is executed live, with output captured and verified by Showboat."
        )

        self._note(demo_path,
            "The analyst evaluates companies across six pillars: Profitability, "
            "Capital & Solvency, Reserve Adequacy (Policy Deep-Dive), Investment "
            "Portfolio, Growth & Opportunity, and Risk Assessment — producing a "
            "composite scored Buy/Sell/Hold recommendation."
        )

        # Analyze each company
        for company_id in company_ids:
            self._note(demo_path, f"## Analyzing {company_id}")

            # Executive Summary
            self._note(demo_path, f"### Executive Summary for {company_id}")
            self._exec(demo_path, "bash",
                f"insurance-analyst analyze {company_id} {data_flag} --report summary"
            )

            # Risk Dashboard
            self._note(demo_path, f"### Risk Dashboard for {company_id}")
            self._exec(demo_path, "bash",
                f"insurance-analyst analyze {company_id} {data_flag} --report risk"
            )

            # JSON output for programmatic access
            self._note(demo_path,
                f"### Machine-Readable Output for {company_id}\n\n"
                f"The analyst also provides JSON output for programmatic consumption:"
            )
            self._exec(demo_path, "bash",
                f"insurance-analyst analyze {company_id} {data_flag} --json-output"
            )

        # Peer comparison if multiple companies
        if len(company_ids) >= 2:
            self._note(demo_path, "## Peer Comparison")
            self._note(demo_path,
                "With multiple companies loaded, the analyst performs relative "
                "value assessment — ranking companies against each other across "
                "key insurance metrics."
            )
            self._exec(demo_path, "bash",
                f"insurance-analyst compare {data_flag}"
            )

        # Verification note
        self._note(demo_path,
            "---\n\n"
            "All outputs above were captured live by Showboat. Run "
            "`showboat verify " + output_file + "` to re-execute every command "
            "and confirm the outputs still match."
        )

        return demo_path

    def generate_walkthrough_demo(
        self,
        output_file: str,
    ) -> str:
        """Generate a Showboat document walking through the codebase and capabilities.

        This creates a linear walkthrough showing how the system works
        internally — useful for code review and onboarding.
        """
        demo_path = str(Path(output_file).resolve())

        self._init(demo_path, "Insurance Expert Analyst — Capability Walkthrough")

        self._note(demo_path,
            "This walkthrough demonstrates the full capabilities of the Insurance "
            "Expert Analyst, from data models through analysis to recommendations."
        )

        # Show project structure
        self._note(demo_path, "## Project Structure")
        self._exec(demo_path, "bash",
            "find src/insurance_analyst -name '*.py' | head -20 | sort"
        )

        # Show the analysis pipeline
        self._note(demo_path, "## Analysis Pipeline Demo")
        self._note(demo_path,
            "Let's walk through a complete analysis using the Python API directly."
        )
        self._exec(demo_path, "python3", (
            "from insurance_analyst.ingestion.sample_data import SampleDataGenerator\n"
            "source = SampleDataGenerator()\n"
            "print('Available companies:', source.list_companies())\n"
            "company = source.load_company('SAFE')\n"
            "print(f'Company: {company.name}')\n"
            "print(f'Lines of Business: {len(company.lines_of_business)}')\n"
            "print(f'Financial Periods: {len(company.financials)}')\n"
            "print(f'AM Best Rating: {company.am_best_rating.value}')\n"
            "print(f'Book Value/Share: ${company.book_value_per_share}')\n"
            "print(f'Price/Book: {company.price_to_book}x')"
        ))

        # Show loss triangle analysis
        self._note(demo_path, "## Loss Development Triangle (Actuarial Core)")
        self._note(demo_path,
            "The analyst uses chain-ladder methodology to project ultimate losses "
            "and estimate IBNR reserves — the same technique actuaries use."
        )
        self._exec(demo_path, "python3", (
            "from insurance_analyst.ingestion.sample_data import SampleDataGenerator\n"
            "source = SampleDataGenerator()\n"
            "company = source.load_company('SAFE')\n"
            "# Find the Personal Auto loss triangle\n"
            "tri = None\n"
            "for lob in company.lob_data:\n"
            "    if lob.loss_triangle:\n"
            "        tri = lob.loss_triangle\n"
            "        print(f'LOB: {lob.lob.value}')\n"
            "        break\n"
            "print(f'Origin Years: {tri.origin_years}')\n"
            "print(f'Development Periods: {tri.development_periods}')\n"
            "print(f'Age-to-Age Factors: {tri.compute_age_to_age_factors()}')\n"
            "print(f'Ultimate Losses: {tri.compute_ultimate_losses(tail_factor=1.02)}')\n"
            "print(f'IBNR Reserves: {tri.compute_ibnr(tail_factor=1.02)}')\n"
            "print(f'Dev Factor Volatility: {tri.development_factor_volatility()}')"
        ))

        # Show recommendation engine
        self._note(demo_path, "## Recommendation Engine")
        self._exec(demo_path, "python3", (
            "from insurance_analyst.ingestion.sample_data import SampleDataGenerator\n"
            "from insurance_analyst.recommendation.engine import RecommendationEngine\n"
            "source = SampleDataGenerator()\n"
            "engine = RecommendationEngine()\n"
            "for cid in source.list_companies():\n"
            "    company = source.load_company(cid)\n"
            "    result = engine.analyze(company)\n"
            "    print(f'{company.name}:')\n"
            "    print(f'  Recommendation: {result.recommendation.value}')\n"
            "    print(f'  Score: {result.composite_score}/100 (Grade: {result.grade})')\n"
            "    print(f'  Conviction: {result.conviction.value}')\n"
            "    print(f'  Trend: {result.overall_trend.value}')\n"
            "    for pillar, score in result.pillar_scores.items():\n"
            "        print(f'    {pillar}: {score:.1f}')\n"
            "    print()"
        ))

        # Show the full CLI
        self._note(demo_path, "## Full CLI Analysis")
        self._exec(demo_path, "bash",
            "insurance-analyst analyze SAFE --sample --report summary"
        )

        # Run tests to prove everything works
        self._note(demo_path, "## Test Suite (Proof of Correctness)")
        self._exec(demo_path, "bash",
            "python -m pytest tests/ -v --tb=short 2>&1 | tail -55"
        )

        self._note(demo_path,
            "---\n\n"
            "This document was generated with Showboat. All code blocks above "
            "were executed live and their outputs captured. Run "
            "`showboat verify " + output_file + "` to re-run and confirm."
        )

        return demo_path

    # ── Showboat command wrappers ──

    def _init(self, file: str, title: str) -> None:
        _run_showboat(["init", file, title], self.workdir)

    def _note(self, file: str, text: str) -> None:
        _run_showboat(["note", file, text], self.workdir)

    def _exec(self, file: str, lang: str, code: str) -> subprocess.CompletedProcess:
        result = _run_showboat(["exec", file, lang, code], self.workdir)
        return result

    def _image(self, file: str, path: str, alt: Optional[str] = None) -> None:
        if alt:
            _run_showboat(["image", file, f"![{alt}]({path})"], self.workdir)
        else:
            _run_showboat(["image", file, path], self.workdir)

    def _pop(self, file: str) -> None:
        _run_showboat(["pop", file], self.workdir)

    def _verify(self, file: str) -> subprocess.CompletedProcess:
        return _run_showboat(["verify", file], self.workdir)


def check_showboat_available() -> bool:
    """Check if Showboat is available on this system."""
    try:
        _find_showboat()
        return True
    except RuntimeError:
        return False
