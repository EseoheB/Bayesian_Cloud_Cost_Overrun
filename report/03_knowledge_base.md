# 3. Knowledge Base

## 3.1 What it does

The Bayesian Network (BN) needs answers to seven questions about each account, such as "Are there idle resources?" or "Did the cost alert fire?". A FinOps analyst doesn't get these answers directly. They get raw data: CPU use per machine, lists of disks, autoscaling settings, the bill, and alert and forecast numbers.

The Knowledge Base (KB) turns this raw data into the BN's answers. It stores the data as **facts** and uses **IF–THEN rules** to reach conclusions. It also tells Search which resources each fix should act on.

## 3.2 How knowledge is stored

**Facts.** Each fact is a small statement, for example:
- `cpu_avg_14d(A001-vm-3, 2.1)`: machine A001-vm-3 used 2.1% CPU on average over 14 days
- `attached_to(A001-disk-1, A001-vm-1)`: disk 1 is attached to machine 1

**Types (ontology).** Each resource has a type, and the types are grouped. For example, a disk is a storage resource, and a storage resource is a resource. A GenAI endpoint is both a compute resource and a GenAI service. One rule passes these groups down, so a rule written for "any GenAI service" works for every GenAI endpoint.

**Rules.** There are 32 IF–THEN rules. Some examples:

| Rule | In plain words |
|---|---|
| `idle_vm` | IF a machine's CPU is below 5%, THEN it is idle |
| `unattached_disk` | IF a disk is attached to nothing, THEN it is orphaned |
| `asg_floor_too_high` | IF a group keeps at least 2× the machines it uses, THEN it is misconfigured |
| `genai_billed` | IF the bill has a GenAI service, THEN a GenAI workload is running |
| `account_has_idle` | IF a resource is idle, THEN its account has idle resources |
| `ev_idle_no` | IF we had all the data AND found no idle resource, THEN `IdleOrphanedResources = No` |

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

## 3.4 Key design choice: "No" versus "don't know"

If an account has no CPU data, we can't say it has *no* idle machines; we simply don't know. Treating missing data as "No" (the **closed-world assumption**) would give the BN wrong evidence and make the account look safer than it is.

So each check lists the data it needs. The KB says "No" only when all of that data is available. If data is missing, it leaves the question out, and the BN estimates it from the other evidence (the **open-world** view). Positive findings are always reported.

This is where the Knowledge Base and the Bayesian Network work together: the KB reports what is certain, and the BN deals with what is uncertain.

## 3.5 Data

The raw data for the 400 synthetic accounts in `data/accounts.csv` is generated with a fixed seed (42) by `python -m knowledge_base.inventory_gen`. Each account's raw data agrees with its row in the CSV. Not every data source is available for every account, as in real companies: billing is always there, the resource list 90% of the time, CPU data 75%, autoscaling settings 70%, traffic data 80% and commitment data 85%. The true outcome (did the account overrun?) is never given to the KB. A separate hand-made file covers the six demo accounts A to F.

## 3.6 Results

Commands: `python -m pytest tests/test_knowledge_base.py -v` (23 tests) and `python -m knowledge_base.run_pipeline`.

| Check | Result |
|---|---|
| Uses only the BN's names and states | Yes, for all 400 accounts |
| Answers that match the CSV | 100% of the answers the KB gives |
| Questions answered per account | 6.2 of 7 on average |
| Answered for... | alert, forecast, GenAI 100%; commitments 87%; traffic 83%; idle 77%; autoscaling 70% |
| Demo accounts A to F | Same evidence as `sample_risks.json` |
| BN review decision, KB evidence vs. complete evidence | Same for 396 of 400 accounts (222 flagged) |

The 100% match shows that the rules are coded correctly. It does not prove they would work on real cloud data, because the raw data was made from the same CSV. The last row shows that the BN still makes good decisions when the KB can't answer every question.

## 3.7 What the KB passes on

- **To the Bayesian Network:** for each account, the evidence (`kb.evidence(account_id)`) and the monthly bill, ready for `assess_account`.
- **To Search:** for each account the planner picks, a map of its resources (`kb.resource_graph(account_id)`): each resource's type, monthly cost and problems, the links between resources, which resources each fix should act on, and which resources could not be checked.
