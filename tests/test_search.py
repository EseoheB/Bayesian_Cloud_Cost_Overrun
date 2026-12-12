# Qiduo (Cloris) Chen | AAI6600 Applied AI | Final Group Project: Integrated AI Decision System | Search component | December 2026
"""Tests for the Search component and its two hand-offs (owner: Qiduo Chen).

Run from the repo root:  python -m pytest tests/test_search.py -v
"""
from dataclasses import fields
from types import SimpleNamespace

import pytest

from knowledge_base import CloudKnowledgeBase
from search_module.resource_steps import build_problem, MINUTES
from search_module.run_search import SearchResult, run_plan, solve_fix, load_plan
from search_module.search import a_star, ucs, bfs


@pytest.fixture(scope="module")
def demo_kb():
    return CloudKnowledgeBase.demo()


@pytest.fixture(scope="module")
def full_kb():
    return CloudKnowledgeBase.from_file()


def make_graph(orphan_disks=0, idle_vms=0, disks_per_vm=1, spare_ips=0, unchecked=0):
    """A small hand-made resource graph in the KB's resource_graph format."""
    nodes, edges, targets = {"T": {"type": "account"}}, [], []
    for i in range(orphan_disks):
        r = f"T-disk-orphan-{i}"
        nodes[r] = {"type": "disk", "findings": ["unattached_disk"], "monthly_cost": 100}
        targets.append(r)
    for i in range(idle_vms):
        vm = f"T-vm-idle-{i}"
        nodes[vm] = {"type": "vm", "findings": ["idle_vm"], "monthly_cost": 500}
        targets.append(vm)
        for j in range(disks_per_vm):
            d = f"T-disk-{i}-{j}"
            nodes[d] = {"type": "disk", "findings": [], "monthly_cost": 50}
            edges.append((d, vm, "attached_to"))
    for i in range(spare_ips):
        ip = f"T-ip-spare-{i}"
        nodes[ip] = {"type": "public_ip", "findings": ["unassociated_ip"], "monthly_cost": 3.65}
        targets.append(ip)
    checks = []
    for i in range(unchecked):
        vm = f"T-vm-nodata-{i}"
        nodes[vm] = {"type": "vm", "findings": [], "monthly_cost": 400}
        checks.append(vm)
    return {"account_id": "T", "nodes": nodes, "edges": edges,
            "fix_targets": {"remove_idle": targets, "fix_autoscaling": [], "cap_genai": []},
            "unchecked": {"remove_idle": checks, "fix_autoscaling": [], "cap_genai": []}}


# ---------------------------------------------------------------------------
# Hand-off 1: Knowledge Base -> Search
# ---------------------------------------------------------------------------
def test_kb_handoff_targets_become_goals(demo_kb):
    graph = demo_kb.resource_graph("E")
    problem = build_problem(graph, "remove_idle")
    assert ("deleted", "E-disk-old") in problem.goal
    # every VM the KB could not check must be inspected
    for vm in graph["unchecked"]["remove_idle"]:
        assert ("inspected", vm) in problem.goal


def test_kb_handoff_steps_only_touch_known_resources(full_kb):
    for account in ["A004", "A010", "A028"]:
        graph = full_kb.resource_graph(account)
        problem = build_problem(graph, "remove_idle")
        for step in problem.steps:
            for _fact, resource in step.add | step.pre:
                assert resource in graph["nodes"], (step.name, resource)


def test_kb_handoff_attached_disks_go_with_idle_vm(full_kb):
    graph = full_kb.resource_graph("A004")        # A004-vm-6 is idle, disk-6 attached
    problem = build_problem(graph, "remove_idle")
    assert {("deleted", "A004-vm-6"), ("deleted", "A004-disk-6")} <= problem.goal


def test_unknown_action_is_rejected(demo_kb):
    with pytest.raises(ValueError):
        build_problem(demo_kb.resource_graph("A"), "buy_commitment")


# ---------------------------------------------------------------------------
# Hand-off 2: Planning -> Search
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("sample", [False, True])
def test_planning_handoff_one_result_per_fix(sample):
    plan, _, kb = load_plan(sample=sample)
    results = run_plan(plan, kb)
    fixes = [p for p in plan
             if (p["action"] if isinstance(p, dict) else p.action) != "review_account"]
    assert len(results) == len(fixes)
    assert all(isinstance(r, SearchResult) and r.solved for r in results)


def test_planning_handoff_accepts_planned_action_objects(demo_kb):
    # The planner returns PlannedAction objects, not dictionaries.
    plan = [SimpleNamespace(step=1, action="review_account", account_id="E",
                            hours_used=2, cost=0, net_saving_added=0),
            SimpleNamespace(step=2, action="remove_idle", account_id="E",
                            hours_used=1, cost=62.5, net_saving_added=100)]
    [r] = run_plan(plan, demo_kb)
    assert r.account_id == "E" and r.action == "remove_idle"
    assert any("E-disk-old" in s for s in r.steps)


def test_search_result_contract_fields(demo_kb):
    r = solve_fix(demo_kb, "A", "cap_genai")
    assert {f.name for f in fields(SearchResult)} == set(vars(r))
    assert r.engineer_cost == pytest.approx(r.minutes / 60 * 62.50, abs=0.01)


# ---------------------------------------------------------------------------
# The search itself
# ---------------------------------------------------------------------------
def test_path_respects_preconditions(full_kb):
    problem = build_problem(full_kb.resource_graph("A028"), "remove_idle")
    state = problem.start
    for step in a_star(problem)["path"]:
        assert step.pre <= state, step.name
        state = state | step.add
    assert problem.is_goal(state)


def test_a_star_matches_ucs_cost(full_kb):
    for account in list(full_kb.accounts())[:120]:
        graph = full_kb.resource_graph(account)
        for action in ("remove_idle", "fix_autoscaling", "cap_genai"):
            problem = build_problem(graph, action)
            assert a_star(problem)["cost"] == ucs(problem)["cost"]


def test_bfs_finds_fewest_steps_not_fewest_minutes():
    # 3 orphan disks + 1 idle VM: the cheapest plan uses more, cheaper steps.
    problem = build_problem(make_graph(orphan_disks=3, idle_vms=1), "remove_idle")
    a, b = a_star(problem), bfs(problem)
    assert len(b["path"]) <= len(a["path"])
    assert b["cost"] >= a["cost"]


def test_heuristic_is_admissible_and_consistent():
    problem = build_problem(make_graph(orphan_disks=2, idle_vms=1, spare_ips=2,
                                       unchecked=2), "remove_idle")
    # enumerate every reachable state
    seen, todo = {problem.start}, [problem.start]
    while todo:
        s = todo.pop()
        for nxt, step, minutes in problem.neighbors(s):
            # consistency on every edge
            assert problem.heuristic(s) <= minutes + problem.heuristic(nxt) + 1e-9
            if nxt not in seen:
                seen.add(nxt)
                todo.append(nxt)
    # admissibility: h(s) <= true cheapest cost from s (found by UCS)
    for s in seen:
        sub = build_problem(make_graph(orphan_disks=2, idle_vms=1, spare_ips=2,
                                       unchecked=2), "remove_idle")
        sub.start = s
        assert problem.heuristic(s) <= ucs(sub)["cost"] + 1e-9


def test_grouped_heuristic_dominates_simple_one(full_kb):
    problem = build_problem(full_kb.resource_graph("A028"), "remove_idle")
    seen, todo = {problem.start}, [problem.start]
    while todo:
        s = todo.pop()
        assert problem.heuristic(s) >= problem.heuristic_simple(s) - 1e-9
        for nxt, _, _ in problem.neighbors(s):
            if nxt not in seen:
                seen.add(nxt)
                todo.append(nxt)


def test_no_step_spans_two_groups(full_kb):
    problem = build_problem(full_kb.resource_graph("A028"), "remove_idle")
    group_of = {}
    for step in problem.steps:
        for fact in step.add | step.pre:
            assert group_of.setdefault(fact, step.group) == step.group


def test_batch_only_when_it_pays_off():
    one = a_star(build_problem(make_graph(orphan_disks=1), "remove_idle"))
    three = a_star(build_problem(make_graph(orphan_disks=3), "remove_idle"))
    single = MINUTES["snapshot_disk"] + MINUTES["delete_disk"]
    assert one["cost"] == single and len(one["path"]) == 2
    batch = MINUTES["clean_orphan_disks_base"] + 3 * MINUTES["clean_orphan_disks_per_disk"]
    assert three["cost"] == min(batch, 3 * single)
    assert any("clean_orphan_disks" in s.name for s in three["path"])


def test_nothing_to_do_is_solved_with_empty_plan():
    r = a_star(build_problem(make_graph(), "remove_idle"))
    assert r["path"] == [] and r["cost"] == 0


@pytest.mark.parametrize("hours", [6, 10, 14])
def test_search_covers_run_system_handoff(full_kb, hours):
    # Planner -> Search on the real data: Search gets the same plan as
    # run_system.py's step 4 and acts on every target that step lists.
    from planning_module.load_risks import BN_DATA, load_risks
    from planning_module.planner import make_plan
    from run_system import search_handoff
    plan, _, _ = make_plan(load_risks(BN_DATA), hours, 500)
    handoff = search_handoff(full_kb, plan)
    results = run_plan(plan, full_kb)
    assert len(results) == len(handoff)
    for r, item in zip(results, handoff):
        assert (r.account_id, r.action) == (item["account_id"], item["action"])
        assert r.solved
        # every listed resource is touched by some step of the A* path
        problem = build_problem(full_kb.resource_graph(r.account_id), r.action)
        touched = {res for step in a_star(problem)["path"] for _f, res in step.add}
        assert set(item["targets"] + item["unchecked"]) <= touched
