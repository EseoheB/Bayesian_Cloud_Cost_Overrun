"""
Step 5: plan quality analysis.
Reruns the planner with different analyst hours and budgets and reports
how the plan, its cost, its time and its net saving change.
"""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from load_risks import BN_DATA, load_risks
from planner import make_plan

HOURS = [6, 8, 10, 12, 14]
BUDGETS = [0, 125, 250, 500, 1000]
ENGINEER_RATE = 62.50   # C$ per hour, same wage source as the BN report


def short_plan(plan):
    """Write a plan compactly, e.g. 'review A, cap_genai A, ...'."""
    return ", ".join(f"{p.action} {p.account_id}" for p in plan)


def run_grid(risks):
    """Run the planner for every hours and budget combination."""
    results = {}
    for hours in HOURS:
        for budget in BUDGETS:
            plan, score, stats = make_plan(risks, hours, budget)
            results[(hours, budget)] = (plan, score, stats)
    return results


def print_hours_table(results, budget=500):
    """How the plan changes as analyst hours change, at a fixed budget."""
    print(f"Effect of analyst hours (budget C${budget}):")
    print(f"{'Hours':>5} {'Net saving':>11} {'Hours used':>10} {'Budget used':>11} "
          f"{'Accounts':>9} {'Value per extra hour':>21}")
    previous = None
    for hours in HOURS:
        plan, score, stats = results[(hours, budget)]
        accounts = sorted({p.account_id for p in plan})
        extra = "" if previous is None else f"C${(score - previous) / 2:,.2f}"
        print(f"{hours:>5} {'C$' + format(score, ',.2f'):>11} {stats['hours_used']:>10g} "
              f"{'C$' + format(stats['budget_used'], '.2f'):>11} {', '.join(accounts):>20} {extra:>21}")
        previous = score
    print(f"(Compare the value per extra hour with the engineer and analyst wage, C${ENGINEER_RATE}/h)")
    print()


def print_budget_table(results, hours=10):
    """How the plan changes as the budget changes, at fixed hours."""
    print(f"Effect of budget ({hours} analyst hours):")
    for budget in BUDGETS:
        plan, score, stats = results[(hours, budget)]
        print(f"  C${budget:>5}: net saving C${score:,.2f}, budget used C${stats['budget_used']:.2f}")
        print(f"          plan: {short_plan(plan)}")
    print()


def draw_chart(results, file_name="plan_quality.png"):
    """Net saving against analyst hours, one line per budget."""
    chart_budgets = [0, 125, 500]
    colours = ["#6aabf1", "#2370cd", "#0e3d7e"]   # one blue, light to dark = small to large budget

    figure, axes = plt.subplots(figsize=(8, 4.8))
    for budget, colour in zip(chart_budgets, colours):
        scores = [results[(h, budget)][1] for h in HOURS]
        axes.plot(HOURS, scores, color=colour, linewidth=2, marker="o", markersize=7,
                  markeredgecolor="white", markeredgewidth=2)
        axes.annotate(f"Budget C${budget}", (HOURS[-1], scores[-1]), xytext=(8, 0),
                      textcoords="offset points", va="center", fontsize=10, color="#191919")

    axes.set_xlabel("Analyst hours per month", color="#666666")
    axes.set_ylabel("Total net saving (C$)", color="#666666")
    axes.set_xticks(HOURS)
    axes.set_xlim(5.5, 16.5)
    axes.grid(axis="y", color="#e6e6e6", linewidth=0.8)
    for side in ["top", "right"]:
        axes.spines[side].set_visible(False)
    for side in ["left", "bottom"]:
        axes.spines[side].set_color("#cccccc")
    axes.tick_params(colors="#666666")

    figure.savefig(file_name, dpi=300, bbox_inches="tight")
    plt.close(figure)
    print(f"Chart saved as {file_name}")


if __name__ == "__main__":
    risks = load_risks(BN_DATA)
    results = run_grid(risks)
    print_hours_table(results)
    print_budget_table(results)
    draw_chart(results)
