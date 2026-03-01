"""Example: Full analysis of sample insurance companies.

Run with:
    python -m examples.sample_analysis

Or use the CLI:
    insurance-analyst demo

Generate a Showboat demo document:
    insurance-analyst showboat-demo -o demo.md
"""

from insurance_analyst.ingestion.sample_data import SampleDataGenerator
from insurance_analyst.recommendation.engine import RecommendationEngine
from insurance_analyst.recommendation.peer_comparison import PeerComparison
from insurance_analyst.recommendation.scenario import ScenarioAnalyzer
from insurance_analyst.reporting.executive_summary import ExecutiveSummaryReport
from insurance_analyst.reporting.detailed_report import DetailedReport
from insurance_analyst.reporting.risk_dashboard import RiskDashboard


def main():
    # Load sample data
    source = SampleDataGenerator()
    companies = source.load_all()

    # Initialize analysis components
    engine = RecommendationEngine()
    scenario_analyzer = ScenarioAnalyzer()
    summary_gen = ExecutiveSummaryReport()
    risk_gen = RiskDashboard()
    detailed_gen = DetailedReport()

    results = []
    for company in companies:
        # Run full analysis
        result = engine.analyze(company)
        scenario = scenario_analyzer.analyze(company)
        results.append((company, result, scenario))

        # Print executive summary
        print(summary_gen.generate(company, result, scenario))
        print()

        # Print risk dashboard
        print(risk_gen.generate(result))
        print()

    # Peer comparison
    if len(companies) >= 2:
        peer_comp = PeerComparison()
        target = companies[0]
        peers = companies[1:]
        target_result = results[0][1]
        peer_results = [r[1] for r in results[1:]]

        pc_result = peer_comp.compare(target, peers, target_result, peer_results)

        print("=" * 78)
        print("  PEER COMPARISON SUMMARY")
        print("=" * 78)
        print(f"  {target.name} — Rank #{pc_result.ranking} of {pc_result.total_peers}")
        print(f"  Relative Score: {pc_result.relative_score:.1f}/100")
        print()
        for m in pc_result.metrics:
            vs = "+" if m.better_than_avg else "-"
            print(f"  {vs} {m.metric_name}: {m.company_value:.4f} (peers: {m.peer_average:.4f})")
        print("=" * 78)


if __name__ == "__main__":
    main()
