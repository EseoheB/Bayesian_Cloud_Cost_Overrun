import pytest

from bayes_module.export_assessments import (
    build_rows,
    build_planner_file,
    build_truth_file,
)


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


def test_hidden_causes_and_the_truth_are_not_in_the_planner_file(exported):
    planner, _ = exported
    for account in planner["accounts"]:
        assert "IdleOrphanedResources" not in account["evidence"]
        assert "AutoscalingMisconfigured" not in account["evidence"]
        assert "actual_overrun" not in account
        assert "true_causes" not in account


def test_truth_file_matches_the_planner_file(exported):
    planner, truth = exported
    planner_ids = [account["account_id"] for account in planner["accounts"]]
    truth_ids = [account["account_id"] for account in truth["accounts"]]
    assert planner_ids == truth_ids

    for account in truth["accounts"]:
        assert isinstance(account["actual_overrun"], bool)
        assert set(account["true_causes"]) >= CAUSE_KEYS