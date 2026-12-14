# Bayesian Network module: monthly cloud cost overrun risk


## What it does

Given what we know about a cloud account (causes of overspend and two warning signals), this module estimates the probability that the account will overrun its monthly cost, then decides whether a human review is worth its cost. It also estimates how much each fix would lower the risk, for the planner. In the integrated system its evidence comes from the Knowledge Base (`knowledge_base/`), and its output goes to the planner. The other components call one function, `assess_account`, or read the exported JSON files described below.

## Setup

Tested with Python 3.13. From the repo root, in Git Bash:

```
python -m venv .venv
source .venv/Scripts/activate
pip install -r requirements.txt
```

In PowerShell, activate with `.venv\Scripts\Activate.ps1`. On macOS or Linux, activate with `source .venv/bin/activate`. Always run commands from the repo root with `python -m ...`.

## Run it

| Command | What it does |
|---|---|
| `python -m pytest tests -v` | Runs all 103 tests: this module (own inference against pgmpy, the hand-off function, the what-if analysis and the planner export), the Knowledge Base, Search and the whole-system run |
| `python -m bayes_module.whatif` | Prints the cause chances and the risk after each combination of fixes for one example account |
| `python -m bayes_module.inference` | Checks all 1,024 stories sum to 1 and prints the seven worked queries |
| `python -m bayes_module.decision` | Prints the decision rule for four bill sizes |
| `python -m bayes_module.scenarios` | Prints the decision table for the four alert and forecast combinations across bill sizes |
| `python -m bayes_module.sensitivity` | Varies the Overrun table and the Traffic Spike and Idle priors and shows whether flags change |
| `python -m bayes_module.data_gen` | Regenerates `data/accounts.csv` (400 synthetic accounts, seed 42, including the hidden true overspend) |
| `python -m bayes_module.evaluate` | Compares the model with simple baselines on the synthetic accounts, including the Knowledge Base evidence |
| `python -m bayes_module.export_assessments` | Reads the Knowledge Base evidence and writes `data/planner_risks.json`, `data/assessments.json` and `data/ground_truth.json` |
| `python -m bayes_module.cost_overrun_module` | Runs the pgmpy version (cross-check only), prints the seven queries, and draws the network diagram. It also prints the original assignment's fixed C$1,000 decision check, kept for comparison. The final rule is in `decision.py` |

## The network

Ten nodes. Edges:

- TrafficSpike and AutoscalingMisconfigured lead to ExcessComputeUsage
- IdleOrphanedResources and CommitmentCoverage lead to SpendInefficiency
- ExcessComputeUsage, SpendInefficiency and GenAIWorkloadRunning lead to MonthlyCostOverrun
- MonthlyCostOverrun leads to CostAnomalyAlert
- MonthlyCostOverrun and GenAIWorkloadRunning lead to ForecastVariance

Node names and states. Use these exact spellings in evidence:

| Node | States | Role |
|---|---|---|
| TrafficSpike | Yes, No | Cause |
| AutoscalingMisconfigured | Yes, No | Cause |
| IdleOrphanedResources | Yes, No | Cause |
| CommitmentCoverage | Low, High | Cause |
| GenAIWorkloadRunning | Yes, No | Cause |
| CostAnomalyAlert | Fired, Not_Fired | Warning signal |
| ForecastVariance | High, Normal | Warning signal |
| ExcessComputeUsage | Yes, No | Internal |
| SpendInefficiency | Yes, No | Internal |
| MonthlyCostOverrun | Yes, No | Outcome (cannot be used as evidence) |

Forecast Variance means an upward revision of more than 10% (High) or not (Normal).

Sensor model simplification: Alert and Forecast are treated as independent of each other once we know whether the overrun happened. Real signals may be correlated, so this is a simplification.

Inference is our own enumeration over all 1,024 stories in `inference.py`. pgmpy is used only in the tests and in `cost_overrun_module.py` to confirm our numbers match to 1e-9.

## Decision rule

- A review costs C$125 (2 hours at C$62.50, the assumptions used in the original assignment report).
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

`evidence` can hold any of the nodes except `MonthlyCostOverrun`. An unknown node, an invalid state, or `MonthlyCostOverrun` as evidence raises `ValueError`.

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

## Planner hand-off

Everything the planner needs is already saved in `data/`, so nobody has to re-run the Bayesian network to use it. To rebuild the files, run `python -m bayes_module.export_assessments` from the repo root.

The flow is Knowledge Base, then Bayesian network, then planner. For each account the exporter takes the evidence from the Knowledge Base (`kb.evidence(account_id)`), runs the network, and writes one entry. Money is in Canadian dollars (C$). Accounts are sorted by expected loss, highest first, and `account_id` is unique, so it is the join key for every file.

### `data/planner_risks.json` (input for the planner)

One entry per account, with the fields the planner expects plus the `evidence` used:

| Field | Meaning |
|---|---|
| account_id | Unique id, such as A235 |
| monthly_bill | The account's monthly bill |
| p_overrun | Probability of a monthly cost overrun, between 0 and 1 |
| avoidable_cost | 10% of the bill, the cost of a missed overrun |
| expected_loss | p_overrun times avoidable_cost |
| p_causes | Chance each fixable cause is present: `idle`, `autoscaling`, `genai` |
| risk_after_fixes | Overrun probability after each combination of fixes (8 keys, from `none` to `idle+autoscaling+genai`) |
| evidence | What the Knowledge Base told the network |

How to read `p_causes`: where the Knowledge Base knows a cause, the value is exactly 1.0 (present) or 0.0 (absent). Where it did not have the data, the network estimates it, so the value is between 0 and 1. `risk_after_fixes["none"]` always equals `p_overrun`.

`risk_after_fixes` comes from a what-if approximation. We infer how likely each cause is from the evidence, set the fixed causes to No in a forward prediction, and scale the result so that `none` equals the account's current risk. This is not a full causal counterfactual, and it assumes a fix removes its cause completely. Fixing a cause that is absent changes nothing.

The review flag in `data/assessments.json` (222 accounts) uses the network's own rule: review when `expected_loss` is above C$125. The planner does not have to follow it. It makes its own choice under its limits (analyst hours and budget), using `p_causes` and `risk_after_fixes`.

### `data/ground_truth.json` (for scoring only)

The planner must not read this file when choosing a plan. Join it to the planner file by `account_id` to score a plan:

| Field | Meaning |
|---|---|
| true_causes | Which causes really exist: idle, autoscaling, genai, traffic_spike, low_commitment (true or false) |
| actual_overrun | True if the account really overran its budget by more than 10% |
| overspend_pct | The true overspend as a share of the bill. An overrun is above 0.10. A negative value means below plan |
| overspend_amount | overspend_pct times the monthly bill, in C$ |
| true_saving | What fixing each cause really removes from the bill, in C$ (idle 8% of the bill, autoscaling 10%, GenAI 10%). It is 0 where the cause is not present, and savings add up across fixes |
| overrun_after_fixes | Whether the account would still overrun after each of the same 8 fix combinations used by `risk_after_fixes` |

`true_saving` is the reduction of the bill. The planner's net saving is a risk drop times the avoidable cost, so the two measure different things. Report both when scoring a plan, and say which is which. The effect sizes are set in `data_gen.py`.

## Files

| File | Purpose |
|---|---|
| `inference.py` | Our own enumeration inference and the probability tables |
| `decision.py` | The review decision rule |
| `assess.py` | The hand-off function `assess_account` |
| `whatif.py` | What-if analysis for the planner: cause chances and risk after fixes |
| `scenarios.py` | Decision table across alert and forecast combinations and bill sizes |
| `sensitivity.py` | Sensitivity analysis on the Overrun table and the priors |
| `data_gen.py` | Synthetic account generator |
| `evaluate.py` | Evaluation against baselines |
| `export_assessments.py` | JSON exports built from Knowledge Base evidence: `planner_risks.json` for the planner, `assessments.json` with the review flags, `ground_truth.json` for scoring only |
| `cost_overrun_module.py` | pgmpy version, used as a cross-check. Its decision section is the original fixed-cost rule from the assignment |
| `../tests/` | Tests |
| `../data/` | `accounts.csv`, `planner_risks.json`, `assessments.json`, `ground_truth.json` |
| `../results/` | Saved outputs of the decision table, sensitivity and evaluation |
| `../v1/` | The original assignment, unchanged |

## Data

All account data is synthetic, generated with a fixed random seed (42) so results can be reproduced. Bill sizes, cause rates and the overspend formula are our own assumptions. We looked at the public FOCUS Sandbox from the FinOps Foundation, but it reports spend by provider, invoice and service, not by customer account, so it could not be used to calibrate account bills.

The generator draws overspend from causes using rules close to the network's own, so the evaluation shows how the model performs under its assumptions. It does not show how it would perform on real accounts.

The Knowledge Base builds raw synthetic inventories from `accounts.csv` and turns them into evidence with its own rules. It answers an average of 6.17 of the 7 evidence questions per account. When a data source is missing, it leaves that question out and the network estimates it. The exported planning files use only this evidence. `planner_risks.json` and `assessments.json` never contain the true outcome. `ground_truth.json` holds the real causes and outcomes, and is for scoring plans only.

Because the inventories were made from the same `accounts.csv`, the Knowledge Base's answers match the true values. So the results below show that the pipeline works as designed, not how it would perform on real cloud accounts.

## Key results

Prior probability of an overrun: 0.4838. With both warning signals (alert fired, forecast high): 0.9598. With neither: 0.0480.

Total cost over 400 synthetic accounts (review costs plus missed overruns, assuming a review always prevents the loss):

| Strategy | Total cost |
|---|---|
| Never review | C$263,573 |
| Review every account | C$50,000 |
| Review when the alert fires | C$41,640 |
| Model, avoidable cost fixed at C$1,000 (same result on signals only or all evidence) | C$30,567 |
| Model, avoidable cost scaled to the bill (signals only: alert and forecast) | C$31,123 |
| Model, avoidable cost scaled to the bill (observable evidence: causes hidden, read from the CSV) | C$29,783 |
| Model, avoidable cost scaled to the bill (Knowledge Base evidence: what the planner files use) | C$29,782 |
| Model, avoidable cost scaled to the bill (all evidence: causes known) | C$29,819 |

The four scaled settings are within about 5% of each other, so this table does not show whether knowing the hidden causes helps. All four cost clearly less than never reviewing, reviewing every account, or the alert-only rule. The Knowledge Base setting reviews 222 accounts and misses 4 overruns, the same counts as the all-evidence setting.

By account size, the extra evidence helps mainly on large accounts (above C$25,000): C$5,375 with Knowledge Base evidence against C$7,500 with signals only. On small and medium accounts the signals-only model costs the same or slightly less, so the integration does not help there.

Full tables, including results by account size, are in `results/evaluation.txt`.
