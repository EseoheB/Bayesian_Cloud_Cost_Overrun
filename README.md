# Integrated AI Decision System: which cloud accounts should a FinOps analyst review?

A FinOps analyst has limited hours and many cloud accounts. This system decides **which accounts to review, in what order, and what to fix**, by connecting four AI components so each one's output becomes the next one's input:

```
 Knowledge Base ──evidence──► Bayesian Network ──risk, flag──► AI Planning ──chosen fixes──► Search (A*)
 (facts + rules)              (P(overrun), what-ifs)          (hours + budget)               (cheapest fix order)
        └──────────────────── resource graph and fix targets ───────────────────────────────────►┘
```

None of the components can answer the question alone: the KB knows facts but not risk, the BN knows risk but not what to do, the planner allocates time but needs risks and fixable causes, and Search needs the planner's choices and the KB's resource graph.

## Team

| Person | Component | Folder |
|---|---|---|
| Jennifer | Knowledge Base, README and report assembly | `knowledge_base/` |
| Rabiat | Bayesian Network, sample data, evaluation | `bayes_module/` |
| Isuri | AI Planning, integration | `planning_module/` |
| Qiduo | Search (A*), demo video and slides | `search_module/` |

## Setup

```
python -m venv .venv
source .venv/bin/activate        # Windows Git Bash: source .venv/Scripts/activate
pip install -r requirements.txt
```

Run everything from the repo root with `python -m ...`.

## Run the whole system

From the repo root, after installing the requirements:

```
python run_system.py
```

Optional: `python run_system.py --hours 6 --budget 500`

It runs the Knowledge Base, the Bayesian Network, the planner and the Search hand-off, and then scores the plan against the ground truth. It prints one section for each stage:

1. **Knowledge Base:** raw data to evidence for 400 accounts
2. **Bayesian Network:** risk, review flag and what-if for every account
3. **Planner:** the best plan for the analyst hours and budget
4. **Search (A\*):** for each fix, the resources it should act on and the cheapest order of engineer steps, with the minutes and engineer cost
5. **Score:** the plan checked against the ground truth (never used to choose the plan)

The default run (10 analyst hours, C$500) should end with a true net saving of C$28,922.02, 4 of 4 real causes fixed and 2 overruns stopped.

Run all tests with: `python -m pytest tests -q` (103 tests)

## Run each part on its own

| Command | What it does |
|---|---|
| `python -m knowledge_base.run_pipeline` | KB → BN on 400 synthetic accounts, writes `data/kb_assessments.json` |
| `python -m knowledge_base.run_pipeline --demo` | KB → BN on demo accounts A to F |
| `python -m knowledge_base.run_pipeline --demo --explain E` | Shows the KB's reasoning for one account |
| `python -m bayes_module.assess` | BN hand-off example |
| `cd planning_module && python run_all.py` | Planner on its own: plan, quality analysis and baseline comparison |

## Hand-offs between components

| From → To | Function | What is passed |
|---|---|---|
| KB → BN | `CloudKnowledgeBase.evidence(account_id)` → `assess_account(evidence, monthly_bill, account_id)` | Evidence dict with the BN's node names and states; unknown nodes left out |
| BN → Planning | `assess_accounts(accounts)` → list of `AccountRisk` (`contracts.py`) | `p_overrun`, `avoidable_cost`, `expected_loss`, `p_causes`, `risk_after_fixes` |
| Planning → Search | `make_plan(risks, hours, budget)` → list of `PlannedAction` | Which fix, on which account, in what order |
| KB → Search | `CloudKnowledgeBase.resource_graph(account_id)` | The account's resources, links between them, and the resources each fix targets |

Details for each component are in its own README: [`knowledge_base/README.md`](knowledge_base/README.md), [`bayes_module/README.md`](bayes_module/README.md).

## Shared assumptions

| Value | Used by |
|---|---|
| Review = 2 analyst hours, C$62.50 per hour (C$125) | BN decision rule, Planning |
| Avoidable cost of an overrun = 10% of the monthly bill | BN, Planning |
| Planner resources: 10 analyst hours, C$500 engineer budget | Planning |
| A fix is allowed only if its cause is more than 30% likely | Planning |
| Traffic spikes and commitment purchases are not fixed by the system | KB fix catalogue, Planning |

## Data

All data is synthetic and reproducible (seed 42).

| File | Made by | Contents |
|---|---|---|
| `data/accounts.csv` | BN | 400 accounts: bill, causes, signals, true outcome |
| `data/kb_inventory.json` | KB | Raw facts per account (resources, billing, traffic, commitments), no true outcome |
| `data/kb_assessments.json` | KB → BN | BN result for each account from KB evidence |
| `data/kb_demo_inventory.json` | KB | Demo accounts A to F |
| `data/planner_risks.json`, `data/assessments.json` | BN | BN results from the KB's evidence, for the planner, and review flags |
| `data/ground_truth.json` | BN | True causes and outcomes, for scoring plans only |

