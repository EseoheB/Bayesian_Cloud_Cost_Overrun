import pytest

from bayes_module.assess import assess_account
from bayes_module.export_assessments import (
    build_rows,
    build_planner_file,
    build_truth_file,
)
from knowledge_base import CloudKnowledgeBase


# The seven fields the planner's AccountRisk expects (from contracts.py).
CONTRACT_FIELDS = {
    "account_id",
    "monthly_bill",
    "p_overrun",
    "avoidable_cost",
    "expected_loss",
    "p_causes",
    "risk_after_fixes",
}

CAUSE_KEYS = {"idle", "autoscaling", "genai"}

RISK_KEYS = {
    "none",
    "idle",
    "autoscaling",
    "genai",
    "idle+autoscaling",
    "idle+genai",
    "autoscaling+genai",
    "idle+autoscaling+genai",
}


@pytest.fixture(scope="module")
def exported():
    rows = build_rows()
    return build_planner_file(rows), build_truth_file(rows)


def test_every_account_has_exactly_the_agreed_fields(exported):
    planner, _ = exported
    for account in planner["accounts"]:
        assert set(account) == CONTRACT_FIELDS | {"evidence"}


def test_account_ids_are_unique(exported):
    planner, _ = exported
    ids = [account["account_id"] for account in planner["accounts"]]
    assert len(ids) == len(set(ids))
    assert len(ids) > 0


def test_cause_and_risk_keys_are_complete(exported):
    planner, _ = exported
    for account in planner["accounts"]:
        assert set(account["p_causes"]) == CAUSE_KEYS
        assert set(account["risk_after_fixes"]) == RISK_KEYS


def test_probabilities_are_between_zero_and_one(exported):
    planner, _ = exported
    for account in planner["accounts"]:
        assert 0 <= account["p_overrun"] <= 1
        for value in account["p_causes"].values():
            assert 0 <= value <= 1
        for value in account["risk_after_fixes"].values():
            assert 0 <= value <= 1


def test_no_fixes_equals_the_current_risk(exported):
    planner, _ = exported
    for account in planner["accounts"]:
        assert account["risk_after_fixes"]["none"] == pytest.approx(
            account["p_overrun"], abs=1e-4
        )


def test_fixing_never_raises_the_risk(exported):
    planner, _ = exported
    for account in planner["accounts"]:
        none = account["risk_after_fixes"]["none"]
        for value in account["risk_after_fixes"].values():
            assert value <= none + 1e-4


def test_money_fields_follow_the_rule(exported):
    planner, _ = exported
    for account in planner["accounts"]:
        assert account["avoidable_cost"] == pytest.approx(
            0.10 * account["monthly_bill"], abs=0.01
        )
        expected = account["p_overrun"] * account["avoidable_cost"]
        # p_overrun is rounded to 4 places, so allow for that.
        assert account["expected_loss"] == pytest.approx(
            expected, abs=0.00005 * account["avoidable_cost"] + 0.01
        )


def test_an_absent_cause_cannot_be_fixed_for_a_benefit(exported):
    planner, _ = exported
    for account in planner["accounts"]:
        for name in CAUSE_KEYS:
            if account["p_causes"][name] == 0:
                assert account["risk_after_fixes"][name] == pytest.approx(
                    account["risk_after_fixes"]["none"], abs=1e-4
                )


def test_the_truth_is_not_in_the_planner_file(exported):
    planner, _ = exported
    for account in planner["accounts"]:
        assert "MonthlyCostOverrun" not in account["evidence"]
        assert "actual_overrun" not in account
        assert "true_causes" not in account


def test_planner_evidence_is_exactly_what_the_knowledge_base_says(exported):
    planner, _ = exported
    kb = CloudKnowledgeBase.from_file()
    for account in planner["accounts"]:
        assert account["evidence"] == kb.evidence(account["account_id"])


def test_planner_risk_matches_the_bn_on_the_knowledge_base_evidence(exported):
    planner, _ = exported
    kb = CloudKnowledgeBase.from_file()
    for account in planner["accounts"]:
        a = account["account_id"]
        result = assess_account(kb.evidence(a), kb.monthly_bill(a), a)
        assert account["p_overrun"] == pytest.approx(result["p_overrun"], abs=1e-4)


def test_a_known_cause_is_certain_and_an_unknown_cause_is_estimated(exported):
    planner, _ = exported
    names = {"idle": "IdleOrphanedResources", "autoscaling": "AutoscalingMisconfigured"}
    saw_unknown = False
    for account in planner["accounts"]:
        for cause, node in names.items():
            state = account["evidence"].get(node)
            value = account["p_causes"][cause]
            if state == "Yes":
                assert value == 1.0
            elif state == "No":
                assert value == 0.0
            else:
                saw_unknown = True
                assert 0.0 < value < 1.0
    assert saw_unknown


def test_truth_file_matches_the_planner_file(exported):
    planner, truth = exported
    planner_ids = [account["account_id"] for account in planner["accounts"]]
    truth_ids = [account["account_id"] for account in truth["accounts"]]
    assert planner_ids == truth_ids

    for account in truth["accounts"]:
        assert isinstance(account["actual_overrun"], bool)
        assert set(account["true_causes"]) >= CAUSE_KEYS


def test_true_overspend_agrees_with_the_overrun_flag_and_the_bill(exported):
    _, truth = exported
    for account in truth["accounts"]:
        assert (account["overspend_pct"] > 0.10) == account["actual_overrun"]
        assert account["overspend_amount"] == pytest.approx(
            account["overspend_pct"] * account["monthly_bill"], abs=0.01
        )


def test_true_saving_only_where_the_cause_is_present(exported):
    _, truth = exported
    effects = {"idle": 0.08, "autoscaling": 0.10, "genai": 0.10}
    for account in truth["accounts"]:
        assert set(account["true_saving"]) == CAUSE_KEYS
        for name in CAUSE_KEYS:
            if account["true_causes"][name]:
                assert account["true_saving"][name] == pytest.approx(
                    effects[name] * account["monthly_bill"], abs=0.01
                )
            else:
                assert account["true_saving"][name] == 0.0


def test_overrun_after_fixes_is_consistent(exported):
    _, truth = exported
    for account in truth["accounts"]:
        after = account["overrun_after_fixes"]
        assert set(after) == RISK_KEYS
        # With no fix, the answer is the real outcome.
        assert after["none"] == account["actual_overrun"]
        # Fixing more never creates an overrun.
        for flag in after.values():
            assert (not flag) or account["actual_overrun"]
        # The full set of fixes can only help.
        if after["none"] is False:
            assert not any(after.values())