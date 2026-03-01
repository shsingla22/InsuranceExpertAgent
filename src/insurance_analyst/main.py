"""CLI entry point and orchestrator for the Insurance Expert Analyst."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import click

from insurance_analyst.ingestion.sample_data import SampleDataGenerator
from insurance_analyst.ingestion.csv_loader import CSVLoader
from insurance_analyst.recommendation.engine import RecommendationEngine
from insurance_analyst.recommendation.peer_comparison import PeerComparison
from insurance_analyst.recommendation.scenario import ScenarioAnalyzer
from insurance_analyst.reporting.detailed_report import DetailedReport
from insurance_analyst.reporting.executive_summary import ExecutiveSummaryReport
from insurance_analyst.reporting.risk_dashboard import RiskDashboard
from insurance_analyst.reporting.showboat_demo import ShowboatDemoGenerator, check_showboat_available


@click.group()
@click.version_option(version="0.1.0", prog_name="Insurance Expert Analyst")
def cli():
    """Insurance Expert Analyst — Deep insurance company financial analysis.

    Analyze insurance companies at the policy level, assess risk and opportunity,
    and generate Buy/Sell/Hold recommendations backed by actuarial rigor.
    """
    pass


@cli.command()
@click.argument("company_id")
@click.option("--data-dir", type=click.Path(exists=True), default=None, help="Directory containing CSV data files")
@click.option("--sample", is_flag=True, default=False, help="Use built-in sample data")
@click.option("--report", type=click.Choice(["summary", "detailed", "risk", "all"]), default="summary", help="Report type to generate")
@click.option("--output", type=click.Path(), default=None, help="Write report to file instead of stdout")
@click.option("--json-output", is_flag=True, default=False, help="Output raw analysis data as JSON")
def analyze(company_id: str, data_dir: str | None, sample: bool, report: str, output: str | None, json_output: bool):
    """Analyze a single insurance company.

    COMPANY_ID is the ticker symbol or NAIC code.

    Examples:

        insurance-analyst analyze SAFE --sample --report summary

        insurance-analyst analyze STRM --sample --report all

        insurance-analyst analyze MYCO --data-dir ./data --report detailed
    """
    # Load data
    if sample:
        source = SampleDataGenerator()
    elif data_dir:
        source = CSVLoader(data_dir)
    else:
        click.echo("Error: Specify either --sample or --data-dir", err=True)
        sys.exit(1)

    available = source.list_companies()
    if company_id not in available:
        click.echo(f"Error: Company '{company_id}' not found. Available: {available}", err=True)
        sys.exit(1)

    company = source.load_company(company_id)

    # Run analysis
    engine = RecommendationEngine()
    result = engine.analyze(company)

    # Run scenario analysis
    scenario_analyzer = ScenarioAnalyzer()
    try:
        scenario = scenario_analyzer.analyze(company)
    except ValueError:
        scenario = None

    # JSON output mode
    if json_output:
        data = {
            "company_id": result.company_id,
            "company_name": result.company_name,
            "recommendation": result.recommendation.value,
            "conviction": result.conviction.value,
            "composite_score": result.composite_score,
            "grade": result.grade,
            "overall_trend": result.overall_trend.value,
            "pillar_scores": result.pillar_scores,
            "pillar_grades": result.pillar_grades,
            "key_thesis": result.key_thesis,
            "top_risks": result.top_risks,
            "top_catalysts": result.top_catalysts,
            "all_warnings": result.all_warnings,
        }
        text = json.dumps(data, indent=2)
        _output(text, output)
        return

    # Generate reports
    sections: list[str] = []

    if report in ("summary", "all"):
        summary_gen = ExecutiveSummaryReport()
        sections.append(summary_gen.generate(company, result, scenario))

    if report in ("risk", "all"):
        risk_gen = RiskDashboard()
        sections.append(risk_gen.generate(result))

    if report in ("detailed", "all"):
        detailed_gen = DetailedReport()
        sections.append(detailed_gen.generate(company, result, scenario))

    text = "\n\n".join(sections)
    _output(text, output)


@cli.command()
@click.option("--data-dir", type=click.Path(exists=True), default=None, help="Directory containing CSV data files")
@click.option("--sample", is_flag=True, default=False, help="Use built-in sample data")
@click.option("--output", type=click.Path(), default=None, help="Write report to file instead of stdout")
def compare(data_dir: str | None, sample: bool, output: str | None):
    """Compare all available companies as a peer group.

    Examples:

        insurance-analyst compare --sample

        insurance-analyst compare --data-dir ./data
    """
    if sample:
        source = SampleDataGenerator()
    elif data_dir:
        source = CSVLoader(data_dir)
    else:
        click.echo("Error: Specify either --sample or --data-dir", err=True)
        sys.exit(1)

    company_ids = source.list_companies()
    if len(company_ids) < 2:
        click.echo("Error: Need at least 2 companies for peer comparison", err=True)
        sys.exit(1)

    companies = [source.load_company(cid) for cid in company_ids]
    engine = RecommendationEngine()
    results = [engine.analyze(c) for c in companies]

    # Print comparative summary
    lines: list[str] = []
    lines.append("=" * 78)
    lines.append("  PEER COMPARISON — INSURANCE EXPERT ANALYST")
    lines.append("=" * 78)
    lines.append("")
    lines.append(f"  {'Company':<25} {'Score':>6} {'Grade':>5} {'Rec':>12} {'Trend':>10}")
    lines.append("  " + "─" * 60)
    for comp, res in sorted(zip(companies, results), key=lambda x: x[1].composite_score, reverse=True):
        lines.append(
            f"  {comp.name:<25} {res.composite_score:>5.1f} {res.grade:>5} "
            f"{res.recommendation.value:>12} {res.overall_trend.value:>10}"
        )
    lines.append("")

    # Detailed peer comparison for each company
    peer_comp = PeerComparison()
    for i, (comp, res) in enumerate(zip(companies, results)):
        peers = [c for j, c in enumerate(companies) if j != i]
        peer_res = [r for j, r in enumerate(results) if j != i]
        pc_result = peer_comp.compare(comp, peers, res, peer_res)

        lines.append(f"  {comp.name} — Rank #{pc_result.ranking} of {pc_result.total_peers}")
        lines.append(f"  {'Metric':<24} {'Value':>10} {'Peer Avg':>10} {'%ile':>6} {'vs Avg':>8}")
        lines.append("  " + "─" * 60)
        for m in pc_result.metrics:
            vs = "Better" if m.better_than_avg else "Worse"
            lines.append(
                f"  {m.metric_name:<24} {m.company_value:>10.4f} {m.peer_average:>10.4f} {m.percentile_rank:>5.0f}% {vs:>8}"
            )
        lines.append("")

    lines.append("=" * 78)
    text = "\n".join(lines)
    _output(text, output)


@cli.command()
def demo():
    """Run a full demonstration with sample data.

    Analyzes two sample companies (SafeHarbor Insurance Group and StormShield
    Casualty Co), generates executive summaries, risk dashboards, and peer
    comparison.
    """
    source = SampleDataGenerator()
    engine = RecommendationEngine()
    scenario_analyzer = ScenarioAnalyzer()
    summary_gen = ExecutiveSummaryReport()
    risk_gen = RiskDashboard()

    for company_id in source.list_companies():
        company = source.load_company(company_id)
        result = engine.analyze(company)

        try:
            scenario = scenario_analyzer.analyze(company)
        except ValueError:
            scenario = None

        # Executive summary
        click.echo(summary_gen.generate(company, result, scenario))
        click.echo("")

        # Risk dashboard
        click.echo(risk_gen.generate(result))
        click.echo("")

    # Peer comparison
    click.echo("Running peer comparison...")
    click.echo("")

    companies = source.load_all()
    results = [engine.analyze(c) for c in companies]

    peer_comp = PeerComparison()
    target = companies[0]
    peers = companies[1:]
    pc_result = peer_comp.compare(target, peers, results[0], results[1:])

    lines = []
    lines.append("=" * 78)
    lines.append("  PEER COMPARISON")
    lines.append("=" * 78)
    lines.append(f"  {target.name} vs Peer Group")
    lines.append(f"  Ranking: #{pc_result.ranking} of {pc_result.total_peers}")
    lines.append(f"  Relative Score: {pc_result.relative_score:.1f}/100")
    lines.append("")
    lines.append(f"  {'Metric':<24} {'Company':>10} {'Peer Avg':>10} {'%ile':>6}")
    lines.append("  " + "─" * 52)
    for m in pc_result.metrics:
        lines.append(f"  {m.metric_name:<24} {m.company_value:>10.4f} {m.peer_average:>10.4f} {m.percentile_rank:>5.0f}%")
    lines.append("=" * 78)
    click.echo("\n".join(lines))


@cli.command("showboat-demo")
@click.option("--output", "-o", type=click.Path(), default="demo.md", help="Output markdown file path")
@click.option("--data-dir", type=click.Path(exists=True), default=None, help="Directory containing CSV data files")
@click.option("--sample", is_flag=True, default=True, help="Use built-in sample data (default)")
@click.option("--company", "-c", multiple=True, default=None, help="Company IDs to analyze (repeatable)")
def showboat_demo(output: str, data_dir: str | None, sample: bool, company: tuple[str, ...]):
    """Generate a Showboat demo document showcasing the analysis.

    Creates an executable markdown document using Showboat that demonstrates
    the Insurance Expert Analyst in action. Each analysis command is run live
    and its output is captured into the document.

    The resulting demo.md can be verified with: showboat verify demo.md

    Requires Showboat to be installed (pip install showboat or uvx showboat).

    Examples:

        insurance-analyst showboat-demo

        insurance-analyst showboat-demo -o analysis-demo.md

        insurance-analyst showboat-demo -c SAFE -c STRM --sample
    """
    if not check_showboat_available():
        click.echo(
            "Error: Showboat is not installed.\n"
            "Install with: pip install showboat\n"
            "Or run via:   uvx showboat --help\n"
            "See: https://simonwillison.net/2026/Feb/10/showboat-and-rodney/",
            err=True,
        )
        sys.exit(1)

    # Determine company list
    if company:
        company_ids = list(company)
    elif sample:
        company_ids = SampleDataGenerator().list_companies()
    elif data_dir:
        company_ids = CSVLoader(data_dir).list_companies()
    else:
        company_ids = SampleDataGenerator().list_companies()

    use_sample = sample or (data_dir is None)

    click.echo(f"Generating Showboat demo document: {output}")
    click.echo(f"Companies: {', '.join(company_ids)}")
    click.echo("")

    generator = ShowboatDemoGenerator()
    demo_path = generator.generate_analysis_demo(
        output_file=output,
        company_ids=company_ids,
        use_sample=use_sample,
        data_dir=data_dir,
    )

    click.echo(f"\nDemo document generated: {demo_path}")
    click.echo(f"Verify with: showboat verify {output}")
    click.echo(f"View commands: showboat extract {output}")


@cli.command("showboat-walkthrough")
@click.option("--output", "-o", type=click.Path(), default="walkthrough.md", help="Output markdown file path")
def showboat_walkthrough(output: str):
    """Generate a Showboat walkthrough of the codebase and capabilities.

    Creates an executable markdown document that walks through how the
    Insurance Expert Analyst works internally — from data models through
    loss triangle analysis to the recommendation engine.

    Useful for code review, onboarding, and demonstrating the system's
    actuarial rigor.

    Requires Showboat to be installed (pip install showboat or uvx showboat).

    Examples:

        insurance-analyst showboat-walkthrough

        insurance-analyst showboat-walkthrough -o code-walkthrough.md
    """
    if not check_showboat_available():
        click.echo(
            "Error: Showboat is not installed.\n"
            "Install with: pip install showboat\n"
            "Or run via:   uvx showboat --help\n"
            "See: https://simonwillison.net/2026/Feb/10/showboat-and-rodney/",
            err=True,
        )
        sys.exit(1)

    click.echo(f"Generating Showboat walkthrough document: {output}")
    click.echo("")

    generator = ShowboatDemoGenerator()
    demo_path = generator.generate_walkthrough_demo(output_file=output)

    click.echo(f"\nWalkthrough document generated: {demo_path}")
    click.echo(f"Verify with: showboat verify {output}")


def _output(text: str, filepath: str | None) -> None:
    """Write text to file or stdout."""
    if filepath:
        Path(filepath).write_text(text)
        click.echo(f"Report written to {filepath}")
    else:
        click.echo(text)


if __name__ == "__main__":
    cli()
