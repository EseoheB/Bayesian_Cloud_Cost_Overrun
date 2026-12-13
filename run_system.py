cat > run_system.py <<'EOF'
"""
One command for the whole system: Knowledge Base -> Bayesian Network ->
Planner -> Search hand-off, then a score against the ground truth.

Run from the repo root:
    python run_system.py
    python run_system.py --hours 6 --budget 500

What happens, in order:
  1. Knowledge Base: turns each account's raw data into evidence.
  2. Bayesian Network: scores every account and writes data/planner_risks.json
     (and assessments.json and ground_truth.json).
  3. Planner: reads planner_risks.json and chooses reviews and fixes within
     the analyst hours and the budget.
  4. Search: for every fix in the plan, the Knowledge Base says which
     resources the fix should act on, and A* finds the cheapest order of
     engineer steps (for example snapshot a disk, then delete it).
  5. Scoring: the plan is compared with ground_truth.json. The planner never
     reads that file when it chooses the plan.
"""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent

# The planning files import each other by plain name (from domain import ...),
# so their folder must be on the path.
sys.path.insert(0, str(ROOT / "planning_module"))

from baseline import final_state, load_ground_truth, true_score  # noqa: E402
from load_risks import BN_DATA, load_risks  # noqa: E402
from planner import make_plan  # noqa: E402

from bayes_module.export_assessments import (  # noqa: E402
    ASSESSMENTS_FILE,
    PLANNER_FILE,
    TRUTH_FILE,
    build_assessments_file,
    build_planner_file,
    build_rows,
    build_truth_file,
    write_json,
)
from knowledge_base import CloudKnowledgeBase  # noqa: E402
from search_module.run_search import run_plan  # noqa: E402

HOURS = 10
BUDGET = 500


def knowledge_base_step():
    """Step 1: load the Knowledge Base and report how much it knows."""
    kb = CloudKnowledgeBase.from_file()
    evidence = kb.all_evidence()
    known = sum(len(answers) for answers in evidence.values()) / len(evidence)
    return kb, {"accounts": len(evidence), "known_per_account": known}


def bayes_step(write_files=True):
    """Step 2: score every account and write the files for the planner."""
    rows = build_rows(use_kb=True)
    planner = build_planner_file(rows)
    assessments = build_assessments_file(rows)
    truth = build_truth_file(rows)

    if write_files:
        write_json(PLANNER_FILE, planner)
        write_json(ASSESSMENTS_FILE, assessments)
        write_json(TRUTH_FILE, truth)

    flagged = sum(1 for account in assessments["accounts"] if account["flag"])
    return {"planner": planner, "flagged": flagged}


def planner_step(hours, budget):
    """Step 3: read the BN's output and choose the plan."""
    risks = load_risks(BN_DATA)
    plan, estimated_saving, stats = make_plan(risks, hours, budget)
    return risks, plan, estimated_saving, stats


def search_handoff(kb, plan):
    """
    Step 4: for each fix step, the resources the fix should act on, and the
    cheapest order of steps that A* finds for it.
    Review steps need no search. Targets come from the Knowledge Base, so the
    planner stays independent of it.
    """
    searched = run_plan(plan, kb)
    fix_steps = [step for step in plan if step.action != "review_account"]
    handoff = []

    for step, found in zip(fix_steps, searched):
        handoff.append({
            "account_id": step.account_id,
            "action": step.action,
            "targets": kb.fix_targets(step.account_id)[step.action],
            "unchecked": kb.unchecked(step.account_id)[step.action],
            "search": found,
        })

    return handoff


def scoring_step(risks, plan, hours, budget):
    """Step 5: score the finished plan against what really happened."""
    state = final_state(plan, risks, hours, budget)
    return true_score(state, load_ground_truth(), budget)


def run_system(hours=HOURS, budget=BUDGET, write_files=True):
    """Run the whole pipeline and return what each step produced."""
    kb, kb_info = knowledge_base_step()
    bn_info = bayes_step(write_files=write_files)
    risks, plan, estimated_saving, stats = planner_step(hours, budget)
    handoff = search_handoff(kb, plan)
    truth_score = scoring_step(risks, plan, hours, budget)

    return {
        "kb": kb_info,
        "bn": bn_info,
        "plan": plan,
        "estimated_saving": estimated_saving,
        "stats": stats,
        "handoff": handoff,
        "truth_score": truth_score,
        "hours": hours,
        "budget": budget,
    }


def section(title):
    print()
    print("=" * 70)
    print(title)
    print("=" * 70)


def print_report(result):
    hours = result["hours"]
    budget = result["budget"]

    section("1. Knowledge Base: raw data to evidence")
    kb = result["kb"]
    print(f"  {kb['accounts']} accounts, "
          f"{kb['known_per_account']:.2f} of 7 evidence questions answered per account")

    section("2. Bayesian Network: risk, flag and what-if for every account")
    print(f"  {len(result['bn']['planner']['accounts'])} accounts scored, "
          f"{result['bn']['flagged']} flagged for review by the network's own rule")
    print("  Wrote data/planner_risks.json, assessments.json and ground_truth.json")

    section(f"3. Planner: best plan ({hours:g} analyst hours, C${budget:g} budget)")
    for step in result["plan"]:
        print(f"  {step.step}. {step.action}({step.account_id})  "
              f"{step.hours_used:g}h, C${step.cost:.2f}, "
              f"adds C${step.net_saving_added:,.2f}")
    stats = result["stats"]
    print(f"  Estimated net saving (BN risk drop x 10% of the bill): "
          f"C${result['estimated_saving']:,.2f}")
    print(f"  Hours used: {stats['hours_used']:g} of {hours:g}, "
          f"budget used: C${stats['budget_used']:.2f} of C${budget:g}")

    section("4. Search: the cheapest order of steps for each fix (A*)")
    if not result["handoff"]:
        print("  The plan has no fix steps.")
    minutes = 0
    for item in result["handoff"]:
        found = item["search"]
        targets = ", ".join(item["targets"]) or "none confirmed"
        print(f"  {item['action']}({item['account_id']}): {targets}")
        if item["unchecked"]:
            print(f"      could not be checked (missing data): "
                  f"{', '.join(item['unchecked'])}")
        for note in found.notes:
            print(f"      note: {note}")
        for number, name in enumerate(found.steps, start=1):
            print(f"      {number}. {name}")
        print(f"      {found.minutes} min = C${found.engineer_cost:.2f} engineer time, "
              f"{found.nodes_expanded} nodes expanded")
        minutes += found.minutes
    print(f"  Whole plan: {minutes} min of engineer time")

    section("5. Score against the ground truth (never used to choose the plan)")
    score = result["truth_score"]
    print(f"  True net saving (real bill reduction minus remediation cost): "
          f"C${score['true_net']:,.2f}")
    print(f"  Real causes fixed: {score['real_fixes']} of {score['fixes']}")
    print(f"  Overruns stopped: {score['overruns_stopped']}")


def main():
    parser = argparse.ArgumentParser(description="Run the whole system.")
    parser.add_argument("--hours", type=float, default=HOURS,
                        help="analyst hours available (default 10)")
    parser.add_argument("--budget", type=float, default=BUDGET,
                        help="remediation budget in C$ (default 500)")
    args = parser.parse_args()

    print_report(run_system(args.hours, args.budget))


if __name__ == "__main__":
    main()
EOF