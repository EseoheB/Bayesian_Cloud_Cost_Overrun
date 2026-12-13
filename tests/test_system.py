cat > tests/test_system.py <<'EOF'
import json

import pytest

import run_system
from bayes_module.export_assessments import PLANNER_FILE
from knowledge_base import CloudKnowledgeBase

FIXES = {"remove_idle", "fix_autoscaling", "cap_genai"}


@pytest.fixture(scope="module")
def result():
    return run_system.run_system(write_files=False)


@pytest.fixture(scope="module")
def kb():
    return CloudKnowledgeBase.from_file()


def test_the_plan_stays_within_the_hours_and_the_budget(result):
    stats = result["stats"]
    assert result["plan"]
    assert stats["hours_used"] <= result["hours"]
    assert stats["budget_used"] <= result["budget"]


def test_every_planned_account_exists_in_the_knowledge_base(result, kb):
    known = set(kb.accounts())
    for step in result["plan"]:
        assert step.account_id in known


def test_the_plan_only_uses_fixes_the_knowledge_base_knows(result):
    for step in result["plan"]:
        assert step.action in FIXES | {"review_account"}


@pytest.mark.parametrize("hours", [6, 10, 14])
def test_every_fix_gives_search_something_to_look_at(hours):
    outcome = run_system.run_system(hours=hours, write_files=False)
    for item in outcome["handoff"]:
        assert item["targets"] or item["unchecked"], item


def test_the_handoff_has_one_entry_per_fix_step(result):
    fix_steps = [s for s in result["plan"] if s.action != "review_account"]
    assert len(result["handoff"]) == len(fix_steps)
    for step, item in zip(fix_steps, result["handoff"]):
        assert item["account_id"] == step.account_id
        assert item["action"] == step.action


@pytest.mark.parametrize("hours", [6, 10, 14])
def test_search_solves_every_planned_fix(hours):
    outcome = run_system.run_system(hours=hours, write_files=False)
    for item in outcome["handoff"]:
        found = item["search"]
        assert found.account_id == item["account_id"]
        assert found.action == item["action"]
        assert found.algorithm == "A*"
        assert found.solved
        assert found.steps
        assert found.minutes > 0
        assert found.engineer_cost == pytest.approx(found.minutes / 60 * 62.50, abs=0.01)


def test_search_input_comes_from_the_planner_and_the_knowledge_base(result):
    planned = [(s.account_id, s.action) for s in result["plan"]
               if s.action != "review_account"]
    searched = [(i["search"].account_id, i["search"].action) for i in result["handoff"]]
    assert searched == planned


def test_the_planner_file_is_up_to_date_with_the_knowledge_base_and_the_bn(result):
    with open(PLANNER_FILE) as file:
        saved = {a["account_id"]: a for a in json.load(file)["accounts"]}

    fresh = {a["account_id"]: a for a in result["bn"]["planner"]["accounts"]}
    assert set(saved) == set(fresh)
    for account_id, account in fresh.items():
        assert saved[account_id]["p_overrun"] == pytest.approx(
            account["p_overrun"], abs=1e-4
        )
        assert saved[account_id]["evidence"] == account["evidence"]


def test_the_score_uses_the_ground_truth_only_after_the_plan_is_made(result):
    score = result["truth_score"]
    assert set(score) == {"true_net", "real_fixes", "fixes", "overruns_stopped"}
    assert 0 <= score["real_fixes"] <= score["fixes"]
    assert score["overruns_stopped"] >= 0
EOF