
import pytest

from bayes_module.assess import assess_account

EXPECTED_KEYS = {
    "account_id", "p_overrun", "monthly_bill",
    "avoidable_cost", "threshold", "expected_loss", "flag",
}


def test_output_has_the_agreed_keys():
    result = assess_account({}, 10000, "A1")
    assert set(result.keys()) == EXPECTED_KEYS


def test_fired_alert_raises_probability():
    prior = assess_account({}, 10000)
    fired = assess_account({"CostAnomalyAlert": "Fired"}, 10000)

    assert fired["p_overrun"] > prior["p_overrun"]


def test_bigger_bill_lowers_threshold():
    small = assess_account({}, 5000)
    large = assess_account({}, 50000)

    assert large["threshold"] < small["threshold"]


def test_quiet_account_flag_depends_on_size():
    evidence = {
        "CostAnomalyAlert": "Not_Fired",
        "ForecastVariance": "Normal"
    }

    small = assess_account(evidence, 20000)
    large = assess_account(evidence, 50000)

    assert small["flag"] is False
    assert large["flag"] is True


@pytest.mark.parametrize("bad_evidence", [
    {"CostAnomalyAlert": "Maybe"},
    {"NotARealNode": "Yes"},
    {"MonthlyCostOverrun": "Yes"},
])
def test_bad_evidence_is_rejected(bad_evidence):
    with pytest.raises(ValueError):
        assess_account(bad_evidence, 10000)
