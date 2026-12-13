# Qiduo (Cloris) Chen | AAI6600 Applied AI | Final Group Project: Integrated AI Decision System | Search component | December 2026
"""
evaluate_search.py
A* compared with the uninformed baselines (UCS and BFS) (owner: Qiduo Chen).

Every fix that has something to do in the 400 synthetic accounts becomes one
search problem. For each problem we record, for every algorithm:
nodes expanded, path cost (minutes), number of steps and run time.

Checks:
    - A* and UCS must find the same (cheapest) cost, since both are optimal
    - BFS finds the fewest steps, which can cost more minutes
    - the heuristic never overestimates: h(start) <= the optimal cost

Run from the repo root:
    python -m search_module.evaluate_search
    python -m search_module.evaluate_search --scale-max 3   (bigger, slower)
Writes results/search_evaluation.txt
"""
import statistics
import time
from collections import defaultdict
from pathlib import Path

from knowledge_base import CloudKnowledgeBase
from search_module.resource_steps import build_problem, ACTIONS
from search_module.search import ALGORITHMS

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "results" / "search_evaluation.txt"


def run_all(kb, repeats=3):
    rows = []
    for account in kb.accounts():
        graph = kb.resource_graph(account)
        for action in ACTIONS:
            problem = build_problem(graph, action)
            if not problem.goal:
                continue
            row = {"account": account, "action": action,
                   "goal_facts": len(problem.goal), "h_start": problem.heuristic(problem.start)}
            for name, algorithm in ALGORITHMS.items():
                times = []
                for _ in range(repeats):
                    began = time.perf_counter()
                    out = algorithm(problem)
                    times.append(time.perf_counter() - began)
                row[name] = {"cost": out["cost"], "steps": len(out["path"]),
                             "expanded": len(out["explored"]),
                             "ms": statistics.median(times) * 1000}
            rows.append(row)
    return rows


def size_band(n):
    if n <= 2:
        return "1-2 goal facts"
    if n <= 5:
        return "3-5 goal facts"
    return "6+ goal facts"


def report(rows):
    lines = []
    say = lines.append
    say(f"Search evaluation: {len(rows)} fix problems from the 400 synthetic accounts")
    say("")

    # 1. Correctness checks
    same = sum(r["A*"]["cost"] == r["UCS"]["cost"] == r["A*-h1"]["cost"] for r in rows)
    admissible = sum(r["h_start"] <= r["A*"]["cost"] + 1e-9 for r in rows)
    bfs_worse = [r for r in rows if r["BFS"]["cost"] > r["A*"]["cost"]]
    say("1. Checks")
    say(f"   A*, A*-h1 and UCS costs are equal:      {same} of {len(rows)}")
    say(f"   h(start) <= optimal cost (admissible):  {admissible} of {len(rows)}")
    say(f"   BFS plan costs more minutes than A*:    {len(bfs_worse)} of {len(rows)}")
    if bfs_worse:
        extra = [r["BFS"]["cost"] - r["A*"]["cost"] for r in bfs_worse]
        say(f"      extra minutes when it does: mean {statistics.mean(extra):.1f}, "
            f"max {max(extra)}")
    say("")

    # 2. Overall and by size
    groups = defaultdict(list)
    for r in rows:
        groups["All problems"].append(r)
        groups[f"  {r['action']}"].append(r)
    for r in rows:
        groups[f"  {size_band(r['goal_facts'])}"].append(r)
    say("2. Mean per problem")
    say(f"   {'Group':<24}{'n':>5}  " + "".join(
        f"{name + ' exp':>10}{name + ' min':>10}" for name in ALGORITHMS)
        + f"{'A* ms':>8}{'UCS ms':>8}")
    for label, rs in groups.items():
        cells = "".join(
            f"{statistics.mean(r[n]['expanded'] for r in rs):>10.1f}"
            f"{statistics.mean(r[n]['cost'] for r in rs):>10.1f}" for n in ALGORITHMS)
        ms = (f"{statistics.mean(r['A*']['ms'] for r in rs):>8.3f}"
              f"{statistics.mean(r['UCS']['ms'] for r in rs):>8.3f}")
        say(f"   {label:<24}{len(rs):>5}  {cells}{ms}")
    say("   exp = nodes expanded, min = path cost in engineer minutes")
    say("   A* uses the grouped heuristic h2; A*-h1 uses one rate for all resources")
    say("")

    # 3. Largest problems
    say("3. The ten largest problems")
    say(f"   {'Account':<9}{'Fix':<17}{'Goal':>5}{'A* exp':>8}{'UCS exp':>9}"
        f"{'BFS exp':>9}{'A* min':>8}{'BFS min':>9}")  # noqa
    for r in sorted(rows, key=lambda r: (-r["UCS"]["expanded"], r["account"]))[:10]:
        say(f"   {r['account']:<9}{r['action']:<17}{r['goal_facts']:>5}"
            f"{r['A*']['expanded']:>8}{r['UCS']['expanded']:>9}{r['BFS']['expanded']:>9}"
            f"{r['A*']['cost']:>8}{r['BFS']['cost']:>9}")
    say("")
    totals = {n: sum(r[n]["expanded"] for r in rows) for n in ALGORITHMS}
    say("Total nodes expanded: " + ", ".join(f"{n} {t}" for n, t in totals.items())
        + f"  (A* expands {100 * (1 - totals['A*'] / totals['UCS']):.0f}% fewer than UCS)")
    return "\n".join(lines)


def scaled_graph(n):
    """A made-up account with n of each kind of problem resource, to see how
    the algorithms grow on accounts bigger than the synthetic ones."""
    nodes, edges = {"S": {"type": "account"}}, []
    targets, unchecked = [], []
    for i in range(n):
        vm, disk = f"S-vm-idle-{i}", f"S-disk-{i}"
        nodes[vm] = {"type": "vm", "findings": ["idle_vm"]}
        nodes[disk] = {"type": "disk", "findings": []}
        edges.append((disk, vm, "attached_to"))
        nodes[f"S-disk-orphan-{i}"] = {"type": "disk", "findings": ["unattached_disk"]}
        nodes[f"S-ip-spare-{i}"] = {"type": "public_ip", "findings": ["unassociated_ip"]}
        nodes[f"S-vm-nodata-{i}"] = {"type": "vm", "findings": []}
        targets += [vm, f"S-disk-orphan-{i}", f"S-ip-spare-{i}"]
        unchecked.append(f"S-vm-nodata-{i}")
    return {"account_id": "S", "nodes": nodes, "edges": edges,
            "fix_targets": {"remove_idle": targets},
            "unchecked": {"remove_idle": unchecked}}


def scaling_report(max_n=2):
    lines = ["4. Scaling test (made-up accounts, remove_idle, n of each problem resource)",
             f"   {'n':>3}{'Goal':>6}" + "".join(f"{name + ' exp':>11}" for name in ALGORITHMS)
             + "".join(f"{name + ' ms':>11}" for name in ALGORITHMS)
             + f"{'A* min':>8}{'BFS min':>9}"]
    for n in range(1, max_n + 1):
        problem = build_problem(scaled_graph(n), "remove_idle")
        cells, ms, cost = "", "", {}
        for name, algorithm in ALGORITHMS.items():
            began = time.perf_counter()
            out = algorithm(problem)
            ms += f"{(time.perf_counter() - began) * 1000:>11.1f}"
            cells += f"{len(out['explored']):>11}"
            cost[name] = out["cost"]
        assert cost["A*"] == cost["UCS"]
        lines.append(f"   {n:>3}{len(problem.goal):>6}{cells}{ms}"
                     f"{cost['A*']:>8}{cost['BFS']:>9}")
    return "\n".join(lines)


def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--scale-max", type=int, default=2,
                        help="largest n in the scaling test (3 needs ~1 min and "
                             "a few GB of memory)")
    args = parser.parse_args()
    kb = CloudKnowledgeBase.from_file()
    text = report(run_all(kb)) + "\n\n" + scaling_report(args.scale_max)
    print(text)
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(text + "\n", encoding="utf-8")
    print(f"\nSaved to {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
