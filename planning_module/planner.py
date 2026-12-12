"""
Planner: forward state-space search that finds the plan with the
highest total net saving within the analyst hours and the budget.
"""
from collections import deque
from dataclasses import dataclass

from domain import CUTOFF, State, apply, can_run, make_actions

# Which checklist box belongs to which fix in the BN's what-if table
FIX_BOXES = {"IdleRemoved": "idle", "AutoscalingFixed": "autoscaling", "GenAICapped": "genai"}
FIX_ORDER = ["idle", "autoscaling", "genai"]   # the order used in the what-if keys
FIX_COSTS = {"idle": 62.50, "autoscaling": 187.50, "genai": 0.0}   # budget each fix uses (C$)
TOP_N = 10   # how many accounts the search looks at


@dataclass
class PlannedAction:
    """One step of the final plan (the planner's output contract)."""
    step: int
    action: str
    account_id: str
    hours_used: float
    cost: float
    net_saving_added: float   # how much this step adds to the plan's net saving (C$)


def fixes_done(state, account_id):
    """Return the what-if key for the fixes done in one account, e.g. 'idle+genai'."""
    done = [FIX_BOXES[box] for box, acc in state.ticked if acc == account_id and box in FIX_BOXES]
    done = [fix for fix in FIX_ORDER if fix in done]
    return "+".join(done) if done else "none"


def net_saving(state, risks, start_budget):
    """Score a state: money avoided by its fixes, minus the budget spent."""
    avoided = 0.0
    for r in risks:
        risk_now = r.risk_after_fixes["none"]
        risk_after = r.risk_after_fixes[fixes_done(state, r.account_id)]
        avoided += (risk_now - risk_after) * r.avoidable_cost
    spent = start_budget - state.budget_left
    return avoided - spent


def is_better(score, state, best_score, best_state):
    """Higher net saving wins; on a tie, the plan using fewer hours wins."""
    if best_state is None or score > best_score + 1e-9:
        return True
    return abs(score - best_score) <= 1e-9 and state.hours_left > best_state.hours_left


def make_plan(risks, hours, budget, top_n=TOP_N):
    """
    Search every reachable state and return the best plan.

    Returns:
        plan (list of PlannedAction), best score (C$), and search statistics.
    """
    risks = select_candidates(risks, top_n)      # keep only the top accounts
    actions = make_actions(risks)
    start = State(ticked=frozenset(), hours_left=hours, budget_left=budget)

    frontier = deque([start])            # states waiting to be explored
    came_from = {start: (None, None)}    # state -> (previous state, action), also the explored list
    best_state = start
    best_score = net_saving(start, risks, budget)
    expanded = 0

    while frontier:
        state = frontier.popleft()
        expanded += 1

        score = net_saving(state, risks, budget)
        if is_better(score, state, best_score, best_state):
            best_state, best_score = state, score

        for action in actions:
            if can_run(action, state):
                new_state = apply(action, state)
                if new_state not in came_from:          # skip duplicate states
                    came_from[new_state] = (state, action)
                    frontier.append(new_state)

    # Trace back from the best state to the start to get the plan in order
    steps = []
    state = best_state
    while came_from[state][0] is not None:
        previous, action = came_from[state]
        steps.append((previous, action, state))
        state = previous
    steps.reverse()

    plan = []
    for number, (before, action, after) in enumerate(steps, start=1):
        added = net_saving(after, risks, budget) - net_saving(before, risks, budget)
        plan.append(PlannedAction(number, action.name, action.account,
                                  action.hours, action.cost, round(added, 2)))

    stats = {"states_expanded": expanded, "states_seen": len(came_from),
             "hours_used": hours - best_state.hours_left,
             "budget_used": budget - best_state.budget_left,
             "accounts_considered": [r.account_id for r in risks]}
    return plan, round(best_score, 2), stats

def best_single_fix(r):
    """Best net saving (C$) any one allowed fix could give in this account."""
    best = 0.0
    for fix, cost in FIX_COSTS.items():
        if r.p_causes[fix] > CUTOFF:                              
            avoided = (r.risk_after_fixes["none"] - r.risk_after_fixes[fix]) * r.avoidable_cost
            best = max(best, avoided - cost)
    return best


def select_candidates(risks, top_n=TOP_N):
    """Keep only the top_n accounts by best single-fix saving (and only if it is above C$0)."""
    worth_it = [r for r in risks if best_single_fix(r) > 0]       # drop accounts where no fix pays
    worth_it.sort(key=best_single_fix, reverse=True)              # best first
    return worth_it[:top_n]                                       # keep the top 8


if __name__ == "__main__":
    from load_risks import BN_DATA, load_risks

    risks = load_risks(BN_DATA)
    plan, score, stats = make_plan(risks, hours=10, budget=500)

    print("Best plan (10 hours, C$500):")
    for p in plan:
        print(f"  {p.step}. {p.action}({p.account_id})  "
              f"{p.hours_used:g}h, C${p.cost:.2f}, adds C${p.net_saving_added:,.2f}")
    print()
    print(f"Total net saving: C${score:,.2f}")
    print(f"Hours used: {stats['hours_used']:g} of 10, budget used: C${stats['budget_used']:.2f} of C$500")
    print(f"States expanded: {stats['states_expanded']}")
