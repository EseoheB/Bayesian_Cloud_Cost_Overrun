"""
Planning domain: the state, the action cards, and the two rules
for using a card (can_run and apply).
"""
from dataclasses import dataclass

CUTOFF = 0.30   # probability threshold for a cause to be considered likely enough to act on


@dataclass(frozen=True)
class State:
    """A snapshot of the world: ticked boxes, hours left, budget left."""
    ticked: frozenset      # pairs like ("Reviewed", "A")
    hours_left: float
    budget_left: float


@dataclass(frozen=True)
class Action:
    """One action card for one account."""
    name: str              # the action name
    account: str           # the account it applies to
    needs: frozenset       # boxes that must be ticked first
    must_not: frozenset    # boxes that must not be ticked yet
    ticks: frozenset       # boxes this action ticks
    hours: float           # analyst hours used
    cost: float            # remediation budget used (C$)


def make_actions(risks):
    """Create every allowed action for every account (grounding)."""
    actions = []
    for r in risks:
        a = r.account_id

        # Review is always allowed
        actions.append(Action(
            name="review_account", account=a,
            needs=frozenset(),
            must_not=frozenset({("Reviewed", a)}),
            ticks=frozenset({("Reviewed", a)}),
            hours=2, cost=0,
        ))

        # remove_idle- only if idle resources are likely enough
        if r.p_causes["idle"] > CUTOFF:
            actions.append(Action(
                name="remove_idle", account=a,
                needs=frozenset({("Reviewed", a)}),
                must_not=frozenset({("IdleRemoved", a)}),
                ticks=frozenset({("IdleRemoved", a)}),
                hours=1, cost=62.50,
            ))

        # fix_autoscaling- only if an autoscaling problem is likely enough
        if r.p_causes["autoscaling"] > CUTOFF:
            actions.append(Action(
                name="fix_autoscaling", account=a,
                needs=frozenset({("Reviewed", a)}),
                must_not=frozenset({("AutoscalingFixed", a)}),
                ticks=frozenset({("AutoscalingFixed", a)}),
                hours=2, cost=187.50,
            ))

        # cap_genai- only if a GenAI workload is likely running
        if r.p_causes["genai"] > CUTOFF:
            actions.append(Action(
                name="cap_genai", account=a,
                needs=frozenset({("Reviewed", a)}),
                must_not=frozenset({("GenAICapped", a)}),
                ticks=frozenset({("GenAICapped", a)}),
                hours=1, cost=0,
            ))

    return actions


def can_run(action, state):
    """True if the action's preconditions are met in this state."""
    has_needs = action.needs <= state.ticked
    nothing_blocking = action.must_not.isdisjoint(state.ticked)
    enough_hours = action.hours <= state.hours_left
    enough_budget = action.cost <= state.budget_left
    return has_needs and nothing_blocking and enough_hours and enough_budget


def apply(action, state):
    """Return the new state after doing the action (the old state is unchanged)."""
    return State(
        ticked=state.ticked | action.ticks,
        hours_left=state.hours_left - action.hours,
        budget_left=state.budget_left - action.cost,
    )


if __name__ == "__main__":
    from load_risks import load_risks

    risks = load_risks("sample_risks.json")
    actions = make_actions(risks)
    print("Actions created:", len(actions))
    for act in actions:
        print(f"  {act.name}({act.account})")

    start = State(ticked=frozenset(), hours_left=10, budget_left=500)
    review_a = actions[0]
    remove_idle_a = actions[1]
    print()
    print("Can review A at start?", can_run(review_a, start))
    print("Can remove idle in A at start?", can_run(remove_idle_a, start))
    after = apply(review_a, start)
    print("After review A:", after.hours_left, "hours,", after.budget_left, "budget,", set(after.ticked))
    print("Can review A again?", can_run(review_a, after))
    print("Can remove idle in A now?", can_run(remove_idle_a, after))
