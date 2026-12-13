# Knowledge Base

The Knowledge Base reads raw data about each cloud account, uses IF–THEN rules to work out what is going on, and gives the answers to the Bayesian Network and to Search.
```
Raw data about an account            Rules                       Answers
(CPU use, disks, billing, ...)  ──►  IF ... THEN ...   ──►   to the Bayesian Network: evidence
                                                            to Search: which resources to fix
```

## A example

Account E has a disk that is not attached to anything.

- **Fact:** `E-disk-old` is a disk, and nothing says it is attached.
- **Rule:** IF a disk is attached to nothing, THEN it is an orphaned resource.
- **Rule:** IF an account has an orphaned resource, THEN `IdleOrphanedResources = Yes`.
- **Answer to the BN:** `{"IdleOrphanedResources": "Yes", ...}`
- **Answer to Search:** "remove_idle should act on `E-disk-old`".

The KB can print this reasoning for any account:

```
python -m knowledge_base.run_pipeline --demo --explain E
```

## The rules

| What the BN needs | We say Yes when... | We say No when... |
|---|---|---|
| IdleOrphanedResources | a VM uses less than 5% CPU, or a disk or IP is attached to nothing | we have the full resource list and CPU data, and found nothing |
| AutoscalingMisconfigured | a group keeps at least 2× more machines than it uses, or can't scale down | we have the autoscaling settings, and found nothing |
| GenAIWorkloadRunning | the bill has a GenAI service, or there is a GenAI endpoint | we have the bill, and found neither |
| TrafficSpike | requests are at least 1.3× the usual level | requests are below 1.3× |
| CommitmentCoverage | `Low` if under 60% | `High` if 60% or more |
| CostAnomalyAlert | `Fired` if spending rose more than 10% | `Not_Fired` otherwise |
| ForecastVariance | `High` if the forecast went up more than 10% | `Normal` otherwise |

These limits are our team's assumptions. They are all at the top of `cloud_rules.py`.

## The most important design choice: "No" vs "don't know"

If we have no CPU data for an account, we can't say it has *no* idle machines. We just don't know.

So the KB only says **No** when it had all the data the check needs. If data is missing, it **leaves the node out**, and the Bayesian Network estimates it. This way the KB never gives the BN wrong information.

## How to use it

```python
from knowledge_base import CloudKnowledgeBase
from bayes_module.assess import assess_account

kb = CloudKnowledgeBase.from_file()      # the 400 accounts
# kb = CloudKnowledgeBase.demo()         # or the 6 demo accounts A to F

evidence = kb.evidence("A001")           # for the Bayesian Network
result = assess_account(evidence, kb.monthly_bill("A001"), "A001")

kb.explain("A001")                       # the reasoning, as text
kb.fix_targets("A001")                   # {"remove_idle": [...], "fix_autoscaling": [...], "cap_genai": [...]}
kb.resource_graph("A001")                # the account's resources and links, for Search
```

**For Search:** `resource_graph` gives:
- `nodes`: each resource, with its type, monthly cost and problems found
- `edges`: links such as `("E-disk-1", "E-vm-1", "attached_to")`
- `fix_targets`: resources a rule confirmed need fixing. If GenAI is only seen on the bill, the billed service (e.g. `Vertex AI`) is the `cap_genai` target, and it appears as a `billed_service` node linked to the account by a `bills` edge
- `unchecked`: resources we couldn't check because data was missing

## Commands

Run these from the repo root:

| Command | What it does |
|---|---|
| `python -m pytest tests/test_knowledge_base.py -v` | Runs the 26 tests |
| `python -m knowledge_base.run_pipeline` | KB → BN for all 400 accounts, saves `data/kb_assessments.json` |
| `python -m knowledge_base.run_pipeline --demo` | The same for demo accounts A to F |
| `python -m knowledge_base.run_pipeline --demo --explain E` | Shows the reasoning for account E |
| `python -m knowledge_base.inventory_gen` | Re-creates the data files |

## Results

- On average the KB answers **6.2 of the 7** BN questions per account. The rest are left for the BN.
- Every answer it gives matches the true values in `accounts.csv`.
- For demo accounts A to F, its **evidence** is exactly the evidence in Isuri's `sample_risks.json`. (The probabilities in that file are older: they came from the BN's earlier Forecast table.)
- The BN's review decision with the KB's answers is the same as with complete information for **396 of 400** accounts.

## Limits of this work

- The data is made up (synthetic), and was made from the same `accounts.csv` we check against. So the match shows the rules are coded correctly, not that they would work on real cloud data.
- The limits (5% CPU, 60% coverage, and so on) are assumptions.

## Files

| File | What's inside |
|---|---|
| `engine.py` | The rule engine: stores facts, runs the rules, explains answers |
| `cloud_rules.py` | Our cloud knowledge: limits, resource types, fixes, and the 34 rules |
| `kb.py` | Loads the data and gives answers to the other components |
| `inventory_gen.py` | Makes the data files |
| `run_pipeline.py` | Runs KB → BN from start to finish |
