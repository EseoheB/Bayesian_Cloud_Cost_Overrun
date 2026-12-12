"""
Step 7: automated tests for the planning component.
Run from the planning_module folder with:  python -m pytest tests -v
"""
import sys
from pathlib import Path

import pytest

MODULE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(MODULE_DIR))
sys.path.append(str(MODULE_DIR.parent))      # repo root: knowledge_base and run_system

from baseline import blind_risks, final_state                     # noqa: E402
from contracts import AccountRisk                                 # noqa: E402
from domain import CUTOFF, State, apply, can_run, make_actions    # noqa: E402
from load_risks import BN_DATA, load_risks                               # noqa: E402
from planner import PlannedAction, make_plan, net_saving          # noqa: E402

SAMPLE = MODULE_DIR / "sample_risks.json"
WHAT_IF_KEYS = {"none", "idle", "autoscaling", "genai", "idle+autoscaling",
                "idle+genai", "autoscaling+genai", "idle+autoscaling+genai"}


@pytest.fixture
def risks():
    return load_risks(SAMPLE)


# ---------- Hand-off 1: BN output -> planner input ----------

def test_bn_output_loads_as_account_risks(risks):
    """Every account arrives as an AccountRisk with sensible values."""
    assert len(risks) == 6
    for r in risks:
        assert isinstance(r, AccountRisk)
        assert 0 <= r.p_overrun <= 1
        assert r.avoidable_cost == pytest.approx(0.10 * r.monthly_bill)
        assert set(r.p_causes) == {"idle", "autoscaling", "genai"}
        assert all(0 <= p <= 1 for p in r.p_causes.values())


def test_what_if_table_is_complete(risks):
    """The BN gives a risk for all 8 fix combinations, and 'none' equals current risk."""
    for r in risks:
        assert set(r.risk_after_fixes) == WHAT_IF_KEYS
        assert r.risk_after_fixes["none"] == pytest.approx(r.p_overrun, abs=1e-3)


def test_planner_accepts_bn_output(risks):
    """The planner runs on the BN's output and returns PlannedAction steps."""
    plan, score, _ = make_plan(risks, hours=10, budget=500)
    assert plan, "expected a non-empty plan"
    assert all(isinstance(step, PlannedAction) for step in plan)
    assert score > 0


# ---------- Hand-off 2: planner output -> next component ----------

def test_plan_output_has_required_fields(risks):
    """Each step carries what the Search component and the report need."""
    plan, _, _ = make_plan(risks, hours=10, budget=500)
    for number, step in enumerate(plan, start=1):
        assert step.step == number
        assert step.account_id in {r.account_id for r in risks}
        assert step.action in {"review_account", "remove_idle", "fix_autoscaling", "cap_genai"}


# ---------- Planner rules ----------

@pytest.mark.parametrize("hours", [0, 2, 6, 10, 14])
@pytest.mark.parametrize("budget", [0, 125, 500])
def test_plan_never_exceeds_resources(risks, hours, budget):
    """Hours and budget used never go over the limits."""
    plan, _, _ = make_plan(risks, hours, budget)
    assert sum(step.hours_used for step in plan) <= hours
    assert sum(step.cost for step in plan) <= budget


def test_review_comes_before_fixes(risks):
    """No fix is planned for an account before that account is reviewed."""
    plan, _, _ = make_plan(risks, hours=14, budget=500)
    reviewed = set()
    for step in plan:
        if step.action == "review_account":
            reviewed.add(step.account_id)
        else:
            assert step.account_id in reviewed


def test_no_action_repeated(risks):
    """The same action is never done twice on the same account."""
    plan, _, _ = make_plan(risks, hours=14, budget=500)
    pairs = [(step.action, step.account_id) for step in plan]
    assert len(pairs) == len(set(pairs))


def test_unlikely_fixes_are_not_created(risks):
    """A fix is only created when the BN says its cause is above the cut-off."""
    cause_of = {"remove_idle": "idle", "fix_autoscaling": "autoscaling", "cap_genai": "genai"}
    by_id = {r.account_id: r for r in risks}
    for action in make_actions(risks):
        if action.name in cause_of:
            assert by_id[action.account].p_causes[cause_of[action.name]] > CUTOFF


def test_no_resources_gives_empty_plan(risks):
    plan, score, _ = make_plan(risks, hours=0, budget=0)
    assert plan == []
    assert score == 0


def test_can_run_and_apply():
    """A review is allowed once, and applying it uses 2 hours."""
    r = AccountRisk("X", 1000, 0.5, 100, 50, {"idle": 0.9, "autoscaling": 0.1, "genai": 0.0},
                    {"none": 0.5})
    review = [a for a in make_actions([r]) if a.name == "review_account"][0]
    start = State(frozenset(), hours_left=3, budget_left=0)
    assert can_run(review, start)
    after = apply(review, start)
    assert after.hours_left == 1
    assert not can_run(review, after)


# ---------- Evaluation ----------

@pytest.mark.parametrize("hours", [6, 10, 14])
def test_bn_guided_beats_planner_without_bn(risks, hours):
    """With the BN's information the plan saves at least as much as without it."""
    guided_plan, guided_score, _ = make_plan(risks, hours, 500)
    blind_plan, _, _ = make_plan(blind_risks(risks), hours, 500)
    blind_score = net_saving(final_state(blind_plan, risks, hours, 500), risks, 500)
    assert guided_score >= blind_score


# ---------- Hand-off 1 on the real data: BN output -> planner ----------

def test_real_bn_output_loads():
    """The real planner_risks.json loads as valid AccountRisk records."""
    real = load_risks(BN_DATA)
    assert len(real) > 0
    assert len({r.account_id for r in real}) == len(real)      # account_id is unique
    for r in real:
        assert 0 <= r.p_overrun <= 1
        assert set(r.p_causes) == {"idle", "autoscaling", "genai"}
        assert all(0 <= p <= 1 for p in r.p_causes.values())
        assert set(r.risk_after_fixes) == WHAT_IF_KEYS


def test_planner_runs_on_real_bn_output():
    """The planner gives a valid plan on the real data within 10 hours and C$500."""
    plan, score, _ = make_plan(load_risks(BN_DATA), hours=10, budget=500)
    assert plan, "expected a non-empty plan"
    assert score > 0
    assert sum(step.hours_used for step in plan) <= 10
    assert sum(step.cost for step in plan) <= 500


# ---------- Hand-off 2: planner -> Search (through the Knowledge Base) ----------

@pytest.fixture(scope="module")
def kb():
    """Load the Knowledge Base once for these tests."""
    from knowledge_base import CloudKnowledgeBase
    return CloudKnowledgeBase.from_file()


@pytest.mark.parametrize("hours", [6, 10, 14])
def test_every_fix_step_reaches_search(kb, hours):
    """Every fix step gives Search a confirmed target or an unchecked resource to act on."""
    from run_system import search_handoff

    plan, _, _ = make_plan(load_risks(BN_DATA), hours, 500)
    handoff = search_handoff(kb, plan)
    fix_steps = [step for step in plan if step.action != "review_account"]

    assert len(handoff) == len(fix_steps)               # one hand-off entry per fix step
    for item, step in zip(handoff, fix_steps):
        assert item["account_id"] == step.account_id
        assert item["action"] == step.action
        assert item["targets"] or item["unchecked"], f"nothing for Search to act on: {item}"