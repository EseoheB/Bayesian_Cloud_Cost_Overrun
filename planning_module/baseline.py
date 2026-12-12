"""
Step 6: compare the BN-guided planner with two simpler baselines.
All three plans are scored the same way, with the BN's what-if risks,
so the comparison is fair.
"""
from dataclasses import replace
from itertools import combinations

from domain import State, apply, can_run, make_actions
from load_risks import BN_DATA, load_risks
from planner import FIX_ORDER, make_plan, net_saving

BLIND_SHARE = 0.10   # baseline assumption: every fix avoids 10% of an account's avoidable cost


def blind_risks(risks):
    """
    Copy the accounts but hide the BN's probabilities.
    The baseline knows each bill and whether GenAI runs (an observed fact),
    but treats every fix as equally useful in every account.
    """
    blind = []
    for r in risks:
        what_if = {}
        for size in range(len(FIX_ORDER) + 1):
            for combo in combinations(FIX_ORDER, size):
                key = "+".join(combo) if combo else "none"
                what_if[key] = 1.0 - BLIND_SHARE * size
        blind.append(replace(
            r,
            p_causes={"idle": 1.0, "autoscaling": 1.0, "genai": r.p_causes["genai"]},
            risk_after_fixes=what_if,
        ))
    return blind


def final_state(plan, risks, hours, budget):
    """Replay a plan's actions from the start to get the state it ends in."""
    lookup = {(a.name, a.account): a for a in make_actions(blind_risks(risks))}
    state = State(ticked=frozenset(), hours_left=hours, budget_left=budget)
    for step in plan:
        state = apply(lookup[(step.action, step.account_id)], state)
    return state


def biggest_bill_first(risks, hours, budget):
    """Rule of thumb: go through accounts from the biggest bill, doing every fix that fits."""
    actions = make_actions(blind_risks(risks))
    state = State(ticked=frozenset(), hours_left=hours, budget_left=budget)
    for r in sorted(risks, key=lambda r: r.monthly_bill, reverse=True):
        for action in actions:
            if action.account == r.account_id and can_run(action, state):
                state = apply(action, state)
    return state


def accounts_in(state):
    return ", ".join(sorted({acc for box, acc in state.ticked if box == "Reviewed"}))


def print_comparison(risks, budget=500):
    """Print the net saving of all three methods at 6, 10 and 14 hours."""
    print(f"Net saving measured with the BN what-if risks (budget C${budget}):")
    print(f"{'Hours':>5} | {'BN-guided planner':>20} | {'Planner without BN':>20} | {'Biggest bill first':>20}")
    for hours in [6, 10, 14]:
        plan, _, _ = make_plan(risks, hours, budget)
        guided = final_state(plan, risks, hours, budget)

        blind_plan, _, _ = make_plan(blind_risks(risks), hours, budget)
        blind = final_state(blind_plan, risks, hours, budget)

        rule = biggest_bill_first(risks, hours, budget)

        cells = []
        for state in [guided, blind, rule]:
            cells.append(f"C${net_saving(state, risks, budget):>9,.2f} ({accounts_in(state)})")
        print(f"{hours:>5} | {cells[0]:>20} | {cells[1]:>20} | {cells[2]:>20}")
    print("(Letters = accounts reviewed)")


if __name__ == "__main__":
    print_comparison(load_risks(BN_DATA))