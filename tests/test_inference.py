
import pytest
from pgmpy.inference import VariableElimination

from bayes_module.inference import query, NODE_STATES
from bayes_module.cost_overrun_module import build_model


CASES = [
    ("MonthlyCostOverrun", {}),
    ("MonthlyCostOverrun", {"CostAnomalyAlert": "Fired"}),
    ("MonthlyCostOverrun", {"CostAnomalyAlert": "Fired", "ForecastVariance": "High"}),
    ("MonthlyCostOverrun", {"CostAnomalyAlert": "Not_Fired", "ForecastVariance": "Normal"}),
    ("AutoscalingMisconfigured", {"ExcessComputeUsage": "Yes"}),
    ("AutoscalingMisconfigured", {"ExcessComputeUsage": "Yes", "TrafficSpike": "Yes"}),
    ("MonthlyCostOverrun", {"CostAnomalyAlert": "Fired", "ForecastVariance": "High",
                            "GenAIWorkloadRunning": "Yes"}),
]

pgmpy_engine = VariableElimination(build_model())


@pytest.mark.parametrize("target, evidence", CASES)
def test_matches_pgmpy(target, evidence):
    mine = query(target, evidence)
    reference = pgmpy_engine.query(
        variables=[target], evidence=evidence, show_progress=False
    )

    for state in NODE_STATES[target]:
        my_probability = mine[state]
        pgmpy_probability = reference.get_value(**{target: state})

        assert abs(my_probability - pgmpy_probability) < 1e-9


@pytest.mark.parametrize("target, evidence", CASES)
def test_probabilities_add_to_one(target, evidence):
    mine = query(target, evidence)

    assert abs(sum(mine.values()) - 1.0) < 1e-9
