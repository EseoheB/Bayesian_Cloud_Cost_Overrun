# Bayesian Network module: monthly cloud cost overrun risk

Owner: Rabiat

## What it does

Given what we know about a cloud account (causes of overspend and two warning signals), this module estimates the probability that the account will overrun its monthly cost, then decides whether a human review is worth its cost. The other components call one function, `assess_account`, and get back a probability and a flag.

## Setup

From the repo root, in Git Bash:

```
python -m venv .venv
source .venv/Scripts/activate
pip install -r requirements.txt
```

On macOS or Linux, activate with `source .venv/bin/activate`. Always run commands from the repo root with `python -m ...`.

## Run it

| Command | What it does |
|---|---|
| `python -m pytest tests -v` | Runs the 21 tests (own inference against pgmpy, and the hand-off function) |
| `python -m bayes_module.inference` | Checks all 1,024 stories sum to 1 and prints the seven worked queries |
| `python -m bayes_module.decision` | Prints the decision rule for four bill sizes |
| `python -m bayes_module.scenarios` | Prints the decision table for the four alert and forecast combinations across bill sizes |
| `python -m bayes_module.sensitivity` | Varies the Overrun table and the Traffic Spike and Idle priors and shows whether flags change |
| `python -m bayes_module.data_gen` | Regenerates `data/accounts.csv` (400 synthetic accounts, seed 42) |
| `python -m bayes_module.evaluate` | Compares the model with simple baselines on the synthetic accounts |
| `python -m bayes_module.export_assessments` | Writes `data/assessments.json` and `data/planning_scenario.json` |
| `python -m bayes_module.cost_overrun_module` | Runs the pgmpy version (cross-check only), prints the seven queries, and draws the network diagram. It also prints the original assignment's fixed C$1,000 decision check, kept for comparison. The final rule is in `decision.py` |

## The network

Ten yes/no style nodes. Edges:

- TrafficSpike and AutoscalingMisconfigured lead to ExcessComputeUsage
- IdleOrphanedResources and CommitmentCoverage lead to SpendInefficiency
- ExcessComputeUsage, SpendInefficiency and GenAIWorkloadRunning lead to MonthlyCostOverrun
- MonthlyCostOverrun leads to CostAnomalyAlert
- MonthlyCostOverrun and GenAIWorkloadRunning lead to ForecastVariance

Forecast Variance means an upward revision of more than 10% (High) or not (Normal).

Sensor model simplification: Alert and Forecast are treated as independent of each other once we know whether the overrun happened. Real signals may be correlated, so this is a simplification.

Inference is our own enumeration over all 1,024 stories in `inference.py`. pgmpy is used only in the tests and in `cost_overrun_module.py` to confirm our numbers match to 1e-9.

## Decision rule

- A review costs C$125 (2 hours at C$62.50).
- The avoidable cost of an overrun is 10% of the monthly bill.
- Flag the account when `p_overrun x avoidable_cost > 125`. This is the same as `p_overrun > 125 / avoidable_cost`.

The same probability gives different decisions for different bill sizes, which is the point of the rule.

## Hand-off contract

Other components should call this function:

```python
from bayes_module.assess import assess_account

result = assess_account(
    evidence={
        "TrafficSpike": "No",
        "CostAnomalyAlert": "Fired",
        "ForecastVariance": "High",
    },
    monthly_bill=20000,
    account_id="A001",     # optional
)
```

`evidence` can hold any of the nodes except `MonthlyCostOverrun`. Valid states for each node are in `NODE_STATES` in `inference.py`. An unknown node, an invalid state, or `MonthlyCostOverrun` as evidence raises `ValueError`.

It returns a dictionary with these keys:

| Key | Meaning |
|---|---|
| account_id | The id passed in (or None) |
| p_overrun | Probability of a monthly cost overrun, between 0 and 1 |
| monthly_bill | The bill passed in |
| avoidable_cost | 10% of the bill |
| threshold | The probability above which a review pays off |
| expected_loss | p_overrun times avoidable_cost |
| flag | True if a review is worth its cost |

## Files

| File | Purpose |
|---|---|
| `inference.py` | Our own enumeration inference and the probability tables |
| `decision.py` | The review decision rule |
| `assess.py` | The hand-off function `assess_account` |
| `scenarios.py` | Decision table across alert and forecast combinations and bill sizes |
| `sensitivity.py` | Sensitivity analysis on the Overrun table and the priors |
| `data_gen.py` | Synthetic account generator |
| `evaluate.py` | Evaluation against baselines |
| `export_assessments.py` | JSON exports for the planning component |
| `cost_overrun_module.py` | pgmpy version, used as a cross-check. Its decision section is the original fixed-cost rule from the assignment |
| `../tests/` | Tests |
| `../data/` | `accounts.csv`, `assessments.json`, `planning_scenario.json` |
| `../results/` | Saved outputs of the decision table, sensitivity and evaluation |
| `../v1/` | The original assignment, unchanged |

## Data

All account data is synthetic, generated with a fixed random seed (42) so results can be reproduced. Bill sizes, cause rates and the overspend formula are our own assumptions. We looked at the public FOCUS Sandbox from the FinOps Foundation, but it reports spend by provider, invoice and service, not by customer account, so it could not be used to calibrate account bills.

The generator draws overspend from causes using rules close to the network's own, so the evaluation shows how the model performs under its assumptions. It does not show how it would perform on real accounts.

`assessments.json` leaves out the true outcome (`actual_overrun`) so no component can see the answer.

## Key results

Prior probability of an overrun: 0.4838. With both warning signals (alert fired, forecast high): 0.9598. With neither: 0.0480.

Total cost over 400 synthetic accounts (review costs plus missed overruns, assuming a review always prevents the loss):

| Strategy | Total cost |
|---|---|
| Never review | C$263,573 |
| Review every account | C$50,000 |
| Review when the alert fires | C$41,640 |
| Model, avoidable cost fixed at C$1,000 (same result on signals only or all evidence) | C$30,567 |
| Model, avoidable cost scaled to the bill (signals only) | C$31,123 |
| Model, avoidable cost scaled to the bill (all evidence) | C$29,819 |

Full tables, including results by account size, are in `results/evaluation.txt`.