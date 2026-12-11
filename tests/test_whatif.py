import copy
import itertools

import pytest

from bayes_module.inference import CPTS, NODE_STATES, query
from bayes_module.whatif import (
    ROOTS,
    FIXABLE,
    fix_combinations,
    fix_key,
    overrun_given_roots,
    what_if,
)


EVIDENCE = {
    "CostAnomalyAlert": "Fired",
    "ForecastVariance": "High",
    "GenAIWorkloadRunning": "Yes",
}


def test_overrun_given_roots_matches_full_enumeration():
    for roots in itertools.product(*[NODE_STATES[node] for node in ROOTS]):
        expected = query("MonthlyCostOverrun", dict(zip(ROOTS, roots)))["Yes"]
        assert overrun_given_roots(roots) == pytest.approx(expected, abs=1e-9)


def test_there_are_eight_fix_combinations():
    keys = [fix_key(chosen) for chosen in fix_combinations()]
    assert len(keys) == 8
    assert keys[0] == "none"
    assert keys[-1] == "idle+autoscaling+genai"


def test_p_causes_match_direct_queries():
    result = what_if(EVIDENCE)
    for name, node in FIXABLE.items():
        expected = query(node, EVIDENCE)["Yes"]
        assert result["p_causes"][name] == pytest.approx(expected, abs=1e-9)


def test_no_fixes_equals_current_risk():
    result = what_if(EVIDENCE)
    current = query("MonthlyCostOverrun", EVIDENCE)["Yes"]
    assert result["risk_after_fixes"]["none"] == pytest.approx(current, abs=1e-9)


def test_fixing_never_raises_the_risk():
    risks = what_if(EVIDENCE)["risk_after_fixes"]
    for value in risks.values():
        assert value <= risks["none"] + 1e-12
    assert risks["idle+autoscaling+genai"] <= min(risks.values()) + 1e-12


def test_fixing_a_cause_that_is_absent_changes_nothing():
    evidence = {
        "CostAnomalyAlert": "Fired",
        "ForecastVariance": "Normal",
        "GenAIWorkloadRunning": "No",
    }
    result = what_if(evidence)
    assert result["p_causes"]["genai"] == pytest.approx(0.0, abs=1e-12)
    risks = result["risk_after_fixes"]
    assert risks["genai"] == pytest.approx(risks["none"], abs=1e-12)


# The planner's sample file was made with the old ForecastVariance table,
# so we rebuild that table here and check we reproduce her numbers.
OLD_FORECAST = {
    ("Yes", "Yes"): 0.90,
    ("Yes", "No"): 0.80,
    ("No", "Yes"): 0.35,
    ("No", "No"): 0.10,
}

SAMPLE_ACCOUNTS = [
    (
        EVIDENCE,
        {"idle": 0.4387, "autoscaling": 0.3302, "genai": 1.0},
        {
            "none": 0.945,
            "idle": 0.8755,
            "autoscaling": 0.8028,
            "genai": 0.6786,
            "idle+autoscaling": 0.7268,
            "idle+genai": 0.6026,
            "autoscaling+genai": 0.5097,
            "idle+autoscaling+genai": 0.4303,
        },
    ),
    (
        {
            "CostAnomalyAlert": "Fired",
            "ForecastVariance": "High",
            "GenAIWorkloadRunning": "No",
            "IdleOrphanedResources": "Yes",
        },
        {"idle": 1.0, "autoscaling": 0.3737, "genai": 0.0},
        {
            "none": 0.9722,
            "idle": 0.7635,
            "autoscaling": 0.7451,
            "genai": 0.9722,
            "idle+autoscaling": 0.5258,
            "idle+genai": 0.7635,
            "autoscaling+genai": 0.7451,
            "idle+autoscaling+genai": 0.5258,
        },
    ),
]


@pytest.mark.parametrize("evidence, p_causes, risk_after_fixes", SAMPLE_ACCOUNTS)
def test_matches_planner_sample_file(evidence, p_causes, risk_after_fixes):
    old_cpts = copy.deepcopy(CPTS)
    old_cpts["ForecastVariance"] = OLD_FORECAST

    result = what_if(evidence, old_cpts)

    for name, expected in p_causes.items():
        assert result["p_causes"][name] == pytest.approx(expected, abs=1e-4)

    for key, expected in risk_after_fixes.items():
        assert result["risk_after_fixes"][key] == pytest.approx(expected, abs=1e-4)