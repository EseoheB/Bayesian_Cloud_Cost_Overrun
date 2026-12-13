"""
Single run point for the planning component.
Runs the planner, the plan quality analysis and the baseline comparison,
prints everything, and saves a copy to results.txt and plan_quality.png.

Run from the planning_module folder with:  python run_all.py
"""
import sys

from analysis import draw_chart, print_budget_table, print_hours_table, run_grid
from baseline import load_ground_truth, print_comparison, print_truth_comparison
from load_risks import BN_DATA, load_risks
from planner import select_candidates
from planner import make_plan

HOURS = 10
BUDGET = 500


class Tee:
    """Send printed text to the screen and to a file at the same time."""
    def __init__(self, *streams):
        self.streams = streams

    def write(self, text):
        for stream in self.streams:
            stream.write(text)

    def flush(self):
        for stream in self.streams:
            stream.flush()


def section(title):
    print()
    print("=" * 70)
    print(title)
    print("=" * 70)


def main():
    risks = load_risks(BN_DATA)

    section("1. Input: accounts from the BN")
    print(f"  {len(risks)} accounts loaded from {BN_DATA.name}")
    print("  Top accounts kept for planning:")
    for r in select_candidates(risks):
        print(f"  {r.account_id}: bill C${r.monthly_bill:,.0f}, P(overrun) {r.p_overrun:.3f}, "
              f"expected loss C${r.expected_loss:,.2f}")

    section(f"2. Best plan ({HOURS} analyst hours, C${BUDGET} budget)")
    plan, score, stats = make_plan(risks, HOURS, BUDGET)
    for p in plan:
        print(f"  {p.step}. {p.action}({p.account_id})  "
              f"{p.hours_used:g}h, C${p.cost:.2f}, adds C${p.net_saving_added:,.2f}")
    print(f"  Total net saving: C${score:,.2f}")
    print(f"  Hours used: {stats['hours_used']:g} of {HOURS}, "
          f"budget used: C${stats['budget_used']:.2f} of C${BUDGET}")
    print(f"  States expanded: {stats['states_expanded']}")

    section("3. Plan quality: effect of hours and budget")
    results = run_grid(risks)
    print_hours_table(results, budget=BUDGET)
    print_budget_table(results, hours=HOURS)
    draw_chart(results)

    section("4. Evaluation: BN-guided planner vs baselines")
    print_comparison(risks, budget=BUDGET)

    section("5. Evaluation against the ground truth (scoring only)")
    print_truth_comparison(risks, load_ground_truth(), budget=BUDGET)


if __name__ == "__main__":
    with open("results.txt", "w") as results_file:
        original = sys.stdout
        sys.stdout = Tee(original, results_file)
        try:
            main()
        finally:
            sys.stdout = original
    print()
    print("Saved: results.txt and plan_quality.png")
