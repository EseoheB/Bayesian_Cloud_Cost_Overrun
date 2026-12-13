# 3. Knowledge Base

## 3.1 What it does

The Bayesian Network (BN) needs answers to seven questions about each account, such as "Are there idle resources?" or "Did the cost alert fire?". A FinOps analyst doesn't get these answers directly. They get raw data: CPU use per machine, lists of disks, autoscaling settings, the bill, and alert and forecast numbers.

The Knowledge Base (KB) turns this raw data into the BN's answers. It stores the data as **facts** and uses **IF–THEN rules** to reach conclusions. It also tells Search which resources each fix should act on.

## 3.2 How knowledge is stored

Figure 3.1 shows the whole Knowledge Base: the resource types, the kinds of facts it is given, the four layers of rules, and what it passes on.

![Figure 3.1: Knowledge Base schema](kb_schema.png)

*Figure 3.1: Knowledge Base schema. Source: `report/kb_schema.dot`.*

**Facts.** Each fact is a small statement, for example:
- `cpu_avg_14d(A001-vm-3, 2.1)`: machine A001-vm-3 used 2.1% CPU on average over 14 days
- `attached_to(A001-disk-1, A001-vm-1)`: disk 1 is attached to machine 1

**Types (ontology).** Each resource has a type, and the types are grouped. For example, a disk is a storage resource, and a storage resource is a resource. A GenAI endpoint is both a compute resource and a GenAI service. One rule passes these groups down, so a rule written for "any GenAI service" works for every GenAI endpoint.

**Rules.** There are 34 IF–THEN rules. Some examples:

| Rule | In plain words |
|---|---|
| `idle_vm` | IF a machine's CPU is below 5%, THEN it is idle |
| `unattached_disk` | IF a disk is attached to nothing, THEN it is orphaned |
| `asg_floor_too_high` | IF a group keeps at least 2× the machines it uses, THEN it is misconfigured |
| `genai_billed` | IF the bill has a GenAI service, THEN a GenAI workload is running |
| `account_has_idle` | IF a resource is idle, THEN its account has idle resources |
| `ev_idle_no` | IF we had all the data AND found no idle resource, THEN `IdleOrphanedResources = No` |
| `genai_billed_cap_target` | IF GenAI is on the bill AND there is no GenAI endpoint, THEN cap the billed GenAI service |

The limits (5% CPU, 2× machines, 1.3× traffic, 60% commitment coverage, and 10% for the alert and forecast) are our team's assumptions. They are kept in one place so they can be changed and tested.

## 3.3 How the KB reasons

We wrote our own **forward-chaining** engine. Forward chaining means: start from the known facts, apply every rule that fits, add the new facts, and repeat until nothing new appears.

Some rules say "UNLESS", for example "a disk is orphaned *unless* it is attached to something". To make sure these give the right answer, the rules run in four **layers**, and each layer finishes before the next starts:

0. Find each resource's type, and which numbers cross a limit
1. Find things that are wrong because something is missing (a disk attached to nothing)
2. Move resource problems up to the account
3. Write the BN's evidence

This is called **stratified negation**. It means the answer does not depend on the order in which the rules run.

The KB remembers which rule and which facts produced each new fact, so it can **explain** any answer. For demo account E:

```
evidence(E, IdleOrphanedResources, Yes)       [rule: ev_idle_yes]
  has_idle(E)                                 [rule: account_has_idle]
    idle_resource(E-disk-old)                 [rule: unattached_disk; no contrary fact found]
      is_a(E-disk-old, disk)                  [rule: type_is_class]
        type(E-disk-old, disk)                [fact from resource inventory]
    belongs_to(E-disk-old, E)                 [fact from resource inventory]
```

## 3.4 Example queries

All outputs below are real, from `data/kb_inventory.json`.

**Query 1: Why does the KB say what it says about account A161?**
A161 is the account with the highest expected loss in the planner's list. Command: `python -m knowledge_base.run_pipeline --explain A161`

```
evidence(A161, TrafficSpike, No)  [rule: ev_signal]
  signal(A161, TrafficSpike, No)  [rule: no_traffic_spike; test: requests < 1.3 x baseline]
    request_ratio(A161, 1.22)  [fact from traffic metrics]
evidence(A161, AutoscalingMisconfigured, ?)  [unknown: not enough data, so the BN will estimate it]
evidence(A161, IdleOrphanedResources, Yes)  [rule: ev_idle_yes]
  has_idle(A161)  [rule: account_has_idle]
    idle_resource(A161-public_ip-spare)  [rule: unassociated_ip; no contrary fact found]
      is_a(A161-public_ip-spare, public_ip)  [rule: type_is_class]
        type(A161-public_ip-spare, public_ip)  [fact from resource inventory]
    belongs_to(A161-public_ip-spare, A161)  [fact from resource inventory]
evidence(A161, CommitmentCoverage, Low)  [rule: ev_signal]
  signal(A161, CommitmentCoverage, Low)  [rule: coverage_low; test: commitment coverage < 60.0%]
    commitment_coverage_pct(A161, 18.9)  [fact from commitment report]
evidence(A161, GenAIWorkloadRunning, No)  [rule: ev_genai_no; no contrary fact found]
  check_complete(A161, genai)  [rule: check_complete_genai]
    account(A161)  [fact from inventory of A161]
    connected(A161, billing)  [fact from inventory of A161]
evidence(A161, CostAnomalyAlert, Fired)  [rule: ev_signal]
  signal(A161, CostAnomalyAlert, Fired)  [rule: alert_fired; test: run-rate rise > 10.0%]
    run_rate_rise_pct(A161, 29.5)  [fact from billing export]
evidence(A161, ForecastVariance, High)  [rule: ev_signal]
  signal(A161, ForecastVariance, High)  [rule: forecast_high; test: forecast revised up > 10.0%]
    forecast_revision_pct(A161, 16.8)  [fact from billing export]
```

Each answer can be traced back to a raw fact. Autoscaling is left unknown because A161's autoscaling settings were not available.

**Query 2: What does the KB pass on for A161?**

```python
>>> kb.evidence("A161")
{'CommitmentCoverage': 'Low', 'CostAnomalyAlert': 'Fired', 'ForecastVariance': 'High',
 'GenAIWorkloadRunning': 'No', 'IdleOrphanedResources': 'Yes', 'TrafficSpike': 'No'}
>>> kb.fix_targets("A161")
{'remove_idle': ['A161-public_ip-spare'], 'fix_autoscaling': [], 'cap_genai': []}
>>> kb.unchecked("A161")
{'remove_idle': ['A161-vm-1', 'A161-vm-2', 'A161-vm-3', 'A161-vm-4', 'A161-vm-5'],
 'fix_autoscaling': ['A161-autoscaling_group-1'], 'cap_genai': []}
```

From this evidence the BN gives A161 an overrun probability of 0.9863 and an expected loss of C$9,863.46 (bill C$100,000), so it is flagged for review. Search gets one confirmed target, the spare IP, and a list of machines and one autoscaling group that could not be checked.

**Query 3: What should cap_genai act on when GenAI is only seen on the bill?**

```python
>>> kb.evidence("A394")["GenAIWorkloadRunning"]
'Yes'
>>> kb.fix_targets("A394")["cap_genai"]
['SageMaker Inference']
>>> kb.resource_graph("A394")["edges"]
[('A394', 'SageMaker Inference', 'bills')]
```

A394 has no resource list, so there is no GenAI endpoint to cap. The rule `genai_billed_cap_target` makes the billed service itself the target. Before this rule was added, 30 accounts had GenAI = Yes but nothing for Search to cap. Now every account with GenAI = Yes has at least one `cap_genai` target (checked by a test).

## 3.5 Key design choice: "No" versus "don't know"

If an account has no CPU data, we can't say it has *no* idle machines; we simply don't know. Treating missing data as "No" (the **closed-world assumption**) would give the BN wrong evidence and make the account look safer than it is.

So each check lists the data it needs. The KB says "No" only when all of that data is available. If data is missing, it leaves the question out, and the BN estimates it from the other evidence (the **open-world** view). Positive findings are always reported.

This is where the Knowledge Base and the Bayesian Network work together: the KB reports what is certain, and the BN deals with what is uncertain.

## 3.6 Data

The raw data for the 400 synthetic accounts in `data/accounts.csv` is generated with a fixed seed (42) by `python -m knowledge_base.inventory_gen`. Each account's raw data agrees with its row in the CSV. Not every data source is available for every account, as in real companies: billing is always there, the resource list 90% of the time, CPU data 75%, autoscaling settings 70%, traffic data 80% and commitment data 85%. The true outcome (did the account overrun?) is never given to the KB. A separate hand-made file covers the six demo accounts A to F.

## 3.7 Results

Commands: `python -m pytest tests/test_knowledge_base.py -v` (26 tests) and `python -m knowledge_base.run_pipeline`.

| Check | Result |
|---|---|
| Uses only the BN's names and states | Yes, for all 400 accounts |
| Answers that match the CSV | 100% of the answers the KB gives |
| Questions answered per account | 6.2 of 7 on average |
| Answered for... | alert, forecast, GenAI 100%; commitments 87%; traffic 83%; idle 77%; autoscaling 70% |
| Demo accounts A to F | Same evidence as `sample_risks.json` (the probabilities in that file came from an older Forecast table) |
| Accounts with GenAI = Yes that have a `cap_genai` target | 100% |
| BN review decision, KB evidence vs. complete evidence | Same for 396 of 400 accounts (222 flagged) |

The 100% match shows that the rules are coded correctly. It does not prove they would work on real cloud data, because the raw data was made from the same CSV. The last row shows that the BN still makes good decisions when the KB can't answer every question.

## 3.8 How the KB feeds the Bayesian Network and Search

The KB is the first step of the pipeline. For every account it produces an evidence dictionary (`kb.evidence(account_id)`) that uses exactly the BN's node names and states. The BN's export (`python -m bayes_module.export_assessments`) reads this evidence directly and passes it, with the monthly bill, to `assess_account`. The resulting overrun probabilities, expected losses, cause probabilities and what-if risks go to the planner in `data/planner_risks.json`. A test checks that the evidence in that file is exactly what the KB says. When the KB has found a cause, the BN treats it as certain: for A161 the idle-resource probability is 1.0. When the KB left a cause out, the BN estimates it: A161's autoscaling probability is 0.39.

For each account the planner chooses, Search gets the account's resource graph (`kb.resource_graph(account_id)`): every resource with its type, monthly cost and findings; the links between resources; the resources each fix should act on (`fix_targets`); and the resources that could not be checked (`unchecked`). So the BN says how likely a problem is and how much it would cost, the planner decides which accounts and fixes are worth the analyst's time, and the KB tells Search exactly where each fix applies.
