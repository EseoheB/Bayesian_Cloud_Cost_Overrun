# Bayesian Network for Monthly Cloud Cost Overrun Risk

Rabiat Blessing Ibrahim
AAI6600: Applied Artificial Intelligence
Richard Rutai, PhD
Northeastern University

## Overview

This project models the risk that a cloud account will go more than 10% over its
monthly budget. A FinOps analyst can use it partway through the month to decide
whether to flag the account for a cost review. The model is a discrete Bayesian
Network with 10 binary nodes and 10 edges, built with pgmpy. It answers queries
with exact inference (Variable Elimination) and applies a cost-based decision rule.

## Files

| File | Purpose |
|---|---|
| `cloud_cost_overrun.ipynb` | Notebook version: builds the model step by step, runs every query, draws the network diagram and applies the decision rule |
| `cloud_cost_overrun.py` | Script version: the same model, queries and decision rule, run from the command line |
| `README.md` | This file: setup, run instructions and expected results |

Both implementation files use identical nodes, edges, CPT values and queries, so
they produce identical results.

## Requirements

Tested with these versions:

| Software | Version |
|---|---|
| Python | 3.13.16 |
| pgmpy | 1.1.2 |
| numpy | 2.4.6 |
| pandas | 2.2.3 |
| networkx | 3.7 |
| matplotlib | 3.10.0 |

Google Colab already includes Python, numpy, pandas, networkx and matplotlib.
Only pgmpy needs to be installed. Install the exact tested version with:

```
pip install pgmpy==1.1.2
```

## How to run the notebook (Google Colab)

1. Go to https://colab.research.google.com and choose **File > Upload notebook**.
2. Select `cloud_cost_overrun.ipynb`.
3. Choose **Runtime > Run all**.

The first cell installs pgmpy and prints its version. The notebook then builds the
model, prints `Model valid: True`, runs every query, draws the network diagram and
prints the decision rule results.

## How to run the script

**In Google Colab:**

1. Open a new notebook and upload `cloud_cost_overrun.py` using the folder icon in
   the left sidebar.
2. Run these two commands in a code cell:

```
!pip install pgmpy==1.1.2
!python cloud_cost_overrun.py
```

**On your own computer:**

```
pip install pgmpy==1.1.2 matplotlib
python cloud_cost_overrun.py
```

The script prints every result to the screen and saves the network diagram as
`cost_overrun_network.png` in the folder it runs from.

## Network structure

| Node | States | Parents |
|---|---|---|
| TrafficSpike | Yes, No | none |
| AutoscalingMisconfigured | Yes, No | none |
| IdleOrphanedResources | Yes, No | none |
| CommitmentCoverage | Low, High | none |
| GenAIWorkloadRunning | Yes, No | none |
| ExcessComputeUsage | Yes, No | TrafficSpike, AutoscalingMisconfigured |
| SpendInefficiency | Yes, No | IdleOrphanedResources, CommitmentCoverage |
| MonthlyCostOverrun | Yes, No | ExcessComputeUsage, SpendInefficiency, GenAIWorkloadRunning |
| CostAnomalyAlert | Fired, Not_Fired | MonthlyCostOverrun |
| ForecastVariance | High, Normal | MonthlyCostOverrun, GenAIWorkloadRunning |

In every CPT, the risk state is listed first, so the first row of each table is
the probability of the risk state. For nodes with parents, the columns follow the
parents' states in the order the parents are listed, with the last parent
changing fastest.

## Expected results

Running either file should print `Model valid: True`, followed by these results
(rounded to four decimals):

| Query | Evidence pattern | Evidence | Result |
|---|---|---|---|
| Prior | No evidence | none | P(MonthlyCostOverrun = Yes) = 0.4838 |
| Query 1 | Single evidence | CostAnomalyAlert = Fired | P(MonthlyCostOverrun = Yes) = 0.8333 |
| Query 2 | Multiple evidence | CostAnomalyAlert = Fired, ForecastVariance = High | P(MonthlyCostOverrun = Yes) = 0.9507 |
| Query 3 | Absence of evidence | CostAnomalyAlert = Not_Fired, ForecastVariance = Normal | P(MonthlyCostOverrun = Yes) = 0.0365 |
| Query 4a | Diagnostic reasoning | ExcessComputeUsage = Yes | P(AutoscalingMisconfigured = Yes) = 0.5870 |
| Query 4b | Explaining away | ExcessComputeUsage = Yes, TrafficSpike = Yes | P(AutoscalingMisconfigured = Yes) = 0.4419 |
| Query 5 | Explaining away with GenAI | CostAnomalyAlert = Fired, ForecastVariance = High, GenAIWorkloadRunning = Yes | P(MonthlyCostOverrun = Yes) = 0.9450 |

To reproduce any single query, run it with Variable Elimination using the evidence
shown in the table. Each query also has its own labelled cell in the notebook.

## Decision rule

The analyst flags an account when P(MonthlyCostOverrun = Yes) is greater than the
cost of a review divided by the avoidable cost of a missed overrun:

- Cost of a review: 2 hours x C$62.50 per hour = C$125
- Avoidable cost of a missed overrun (base case): C$1,000
- Flag threshold: 125 / 1,000 = 0.125

Expected decisions:

| Situation | P(Overrun) | Decision |
|---|---|---|
| Prior (no evidence) | 0.4838 | Flag for review |
| Query 1 | 0.8333 | Flag for review |
| Query 2 | 0.9507 | Flag for review |
| Query 3 | 0.0365 | No review needed |
| Query 5 | 0.9450 | Flag for review |

The sensitivity check repeats the rule with missed-overrun costs of C$500, C$1,000
and C$2,000 (thresholds 0.25, 0.125 and 0.0625). The same four situations are
flagged in every case. Query 3 would only be flagged if a missed overrun cost more
than C$3,420.

## Notes

- When pgmpy is first imported in the notebook, it may show a `FutureWarning` about
  `StructureScore`. This comes from inside pgmpy, does not affect the model and can
  be ignored. The script hides it automatically.
- The model's design, CPT sources and analysis are explained in the accompanying
  APA report.
