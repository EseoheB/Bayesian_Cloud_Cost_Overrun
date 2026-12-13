# Qiduo (Cloris) Chen | AAI6600 Applied AI | Final Group Project: Integrated AI Decision System | Search component | December 2026
"""
run_search.py
Runs Search on every fix step of a plan (owner: Qiduo Chen).

Hand-offs:
    Planning -> Search : a list of PlannedAction steps (action, account_id)
    KB       -> Search : kb.resource_graph(account_id)
    Search   -> output : a SearchResult per fix step (data contract below)

Run from the repo root:
    python -m search_module.run_search              # the planner's plan, A*
    python -m search_module.run_search --sample     # planner's sample accounts A-F
    python -m search_module.run_search --compare    # also UCS and BFS
    python -m search_module.run_search --account A028 --action remove_idle
                                                    # one fix in one of the 400 accounts
"""
import argparse
import json
import time
from dataclasses import dataclass, asdict
from pathlib import Path

from knowledge_base import CloudKnowledgeBase
from search_module.resource_steps import build_problem, ENGINEER_RATE
from search_module.search import ALGORITHMS

ROOT = Path(__file__).resolve().parent.parent


@dataclass
class SearchResult:
    """Data contract: what Search returns for one planned fix."""
    account_id: str
    action: str
    algorithm: str
    steps: list            # step names in order, e.g. ["snapshot_disk E-disk-old", ...]
    minutes: int           # total engineer minutes of the sequence
    engineer_cost: float   # minutes / 60 x C$62.50
    nodes_expanded: int
    max_frontier: int
    run_time_ms: float
    notes: list            # e.g. "the KB confirmed no resources for this fix"
    solved: bool


def _field(item, name):
    """Plan steps may be PlannedAction objects or plain dictionaries."""
    return item[name] if isinstance(item, dict) else getattr(item, name)


def solve_fix(kb, account_id, action, algorithm="A*"):
    """Solve one planned fix in one account and return a SearchResult."""
    problem = build_problem(kb.resource_graph(account_id), action)
    began = time.perf_counter()
    out = ALGORITHMS[algorithm](problem)
    run_time = (time.perf_counter() - began) * 1000
    path = out["path"] or []
    minutes = out["cost"] or 0
    return SearchResult(
        account_id=account_id, action=action, algorithm=algorithm,
        steps=[s.name for s in path], minutes=minutes,
        engineer_cost=round(minutes / 60 * ENGINEER_RATE, 2),
        nodes_expanded=len(out["explored"]), max_frontier=out["max_frontier"],
        run_time_ms=round(run_time, 3), notes=list(problem.notes),
        solved=out["path"] is not None)


def run_plan(plan, kb, algorithm="A*"):
    """Planning -> Search hand-off: one SearchResult per fix step.

    review_account steps need no search and are skipped.
    """
    results = []
    for item in plan:
        action = _field(item, "action")
        if action == "review_account":
            continue
        results.append(solve_fix(kb, _field(item, "account_id"), action, algorithm))
    return results


def load_plan(sample=False):
    """Get the plan from the real planner (planning_module.make_plan).

    Default: the planner run on the BN's output for the 400 accounts
    (data/planner_risks.json), with the full Knowledge Base, exactly as in
    run_system.py.
    sample=True: the planner run on its small sample accounts A-F, with the
    demo Knowledge Base.
    Returns (plan, where the plan came from, the matching Knowledge Base).
    """
    from planning_module.load_risks import BN_DATA, load_risks
    from planning_module.planner import make_plan
    if sample:
        risks = load_risks(str(ROOT / "tests" / "fixtures" / "sample_risks.json"))
        plan, _, _ = make_plan(risks, 10, 500)
        return plan, "planner on sample_risks.json (10 h, C$500)", CloudKnowledgeBase.demo()
    plan, _, _ = make_plan(load_risks(BN_DATA), 10, 500)
    return plan, "planner on data/planner_risks.json (10 h, C$500)", CloudKnowledgeBase.from_file()


def print_result(r):
    print(f"\n{r.action} in account {r.account_id}  [{r.algorithm}]")
    for note in r.notes:
        print(f"  note: {note}")
    if not r.steps:
        print("  nothing to do")
    for i, step in enumerate(r.steps, 1):
        print(f"  {i}. {step}")
    print(f"  total: {r.minutes} min = C${r.engineer_cost:.2f} engineer time"
          f" | nodes expanded {r.nodes_expanded}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compare", action="store_true",
                        help="also run UCS and BFS on every fix")
    parser.add_argument("--sample", action="store_true",
                        help="use the planner's small sample accounts A-F")
    parser.add_argument("--json", action="store_true",
                        help="print the results as JSON")
    parser.add_argument("--account", help="solve one fix in one of the 400 "
                        "synthetic accounts instead of the sample plan, e.g. A028")
    parser.add_argument("--action", default="remove_idle",
                        help="the fix to solve with --account (default remove_idle)")
    args = parser.parse_args()

    if args.account:
        kb = CloudKnowledgeBase.from_file()
        for name in ALGORITHMS:
            r = solve_fix(kb, args.account, args.action, name)
            if name == "A*":
                print_result(r)
                print(f"\n{'Algorithm':<10}{'Minutes':>8}{'Steps':>7}{'Expanded':>10}")
            print(f"{name:<10}{r.minutes:>8}{len(r.steps):>7}{r.nodes_expanded:>10}")
        return

    plan, source, kb = load_plan(sample=args.sample)
    results = run_plan(plan, kb)
    if args.json:
        print(json.dumps([asdict(r) for r in results], indent=2))
        return

    print(f"Plan source: {source}")
    for r in results:
        print_result(r)
    print(f"\nWhole plan: {sum(r.minutes for r in results)} min of engineer time")

    if args.compare:
        print(f"\n{'Fix':<22}{'Algorithm':<10}{'Minutes':>8}{'Steps':>7}"
              f"{'Expanded':>10}{'Time (ms)':>11}")
        for item in plan:
            if _field(item, "action") == "review_account":
                continue
            for name in ALGORITHMS:
                r = solve_fix(kb, _field(item, "account_id"),
                              _field(item, "action"), name)
                print(f"{r.action + ' ' + r.account_id:<22}{name:<10}"
                      f"{r.minutes:>8}{len(r.steps):>7}{r.nodes_expanded:>10}"
                      f"{r.run_time_ms:>11.2f}")


if __name__ == "__main__":
    main()
