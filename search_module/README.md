# Search module (Qiduo)

## In one sentence

For every fix in the planner's plan (for example "remove idle resources in account A"), Search finds the **exact resource steps, in order, that do the fix in the fewest engineer minutes**, using A* adapted from my maze assignment.

## Where it sits in the pipeline

```
Knowledge Base ──► Bayesian Network ──► Planning ──► Search
      │                                               ▲
      └──────────── resource_graph(account) ──────────┘
```

| Hand-off | What is passed | Format |
|---|---|---|
| Planning → Search | the plan: which fix, in which account | list of `PlannedAction` (fields `action`, `account_id`); dicts also work |
| KB → Search | the account's resources, links (disk `attached_to` VM), confirmed fix targets, and resources the KB could not check | `kb.resource_graph(account_id)` |
| Search → output | the step sequence and its cost | `SearchResult` dataclass in `run_search.py` |

## The search problem (one planned fix in one account)

| Part | Definition |
|---|---|
| State | the set of facts that are true, e.g. `("snapshot", "A004-disk-6")`, `("deleted", "A004-vm-6")` |
| Start | nothing done yet (empty set) |
| Actions | resource steps with preconditions, e.g. `delete_disk d` needs `snapshot d` and `detach d` first; plus **batch steps** such as `decommission_vm` (VM and its disks in one go) or `clean_orphan_disks` (one script for all orphaned disks) |
| Step cost | minutes of engineer time (`MINUTES` in `resource_steps.py`, team assumptions) |
| Goal | every target is handled: idle VMs and their disks deleted, orphaned disks deleted, spare IPs released, ASG settings fixed, GenAI endpoints capped, and every resource the KB could not check is inspected |
| Informed search | A* with the grouped heuristic h2 (A* with the simpler h1 is also reported) |
| Uninformed baselines | UCS (also optimal, so it shows how many states the heuristic saves) and BFS (fewest steps, not fewest minutes) |

Batch steps are what make the problem worth searching: a batch costs less per resource when there are several resources and more when there is only one, so the cheapest mix of single and batch steps changes from account to account.

## Heuristics and why they are admissible

Let `rate(s) = minutes(s) / (number of goal facts step s adds)`.

**h1 (the planning team's suggestion):** missing goal facts × the cheapest `rate` of any step.
Every missing goal fact must still be added by some step, and no step adds one for less than the cheapest rate, so h1 never overestimates. A step that adds k goal facts costs at least k × that rate and lowers h1 by exactly k × that rate, so h1 is also consistent.

**h2 (used by default):** for each missing goal fact, the cheapest `rate` *inside its own group*, added up.
Steps are put into groups automatically: two steps are in the same group if they share any fact (for example `snapshot_disk d`, `delete_disk d` and `decommission_vm v` all touch `d`). A step therefore only adds goal facts of its own group, and the missing facts of group G can only be added by steps of G, which cost at least (missing facts of G) × rate(G). Adding the groups up never overestimates, so h2 is admissible, and by the same argument as h1 it is consistent. Since every group rate is at least the overall cheapest rate, h2 ≥ h1 for every state, so A* with h2 never expands more states than A* with h1.

The tests check all of this directly: `test_heuristic_is_admissible_and_consistent` enumerates every reachable state of a test account and compares h with the true cheapest remaining cost found by UCS.

## Results (`results/search_evaluation.txt`)

477 fix problems from the 400 synthetic accounts:

- A* (h2), A* (h1) and UCS always find the same cheapest cost, and h(start) is never above it.
- BFS finds a plan that costs more minutes in 122 of 477 problems (it minimises steps, not minutes).
- Total states expanded: A* 1,746, A* with h1 2,188, UCS 3,494, BFS 2,569, so A* expands 50% fewer than UCS.
- On the largest real problems (8 goal facts), A* expands 18 states and UCS 163.

Where A* does **not** help: most problems are tiny (382 of 477 have one or two goal facts, e.g. one GenAI endpoint to cap), and there every algorithm expands about 2 states. The gain only shows on `remove_idle` in accounts with several problem resources.

Scaling test (made-up accounts with n of each problem resource): the state space grows exponentially. At n = 3 (15 goal facts, run with `--scale-max 3`) A* expanded about 468,000 states, A* with h1 648,000 and UCS 841,000. The heuristic cuts the search roughly in half but does not stop the growth. Because the groups never interact, a larger system could solve each group separately and add the results.

## From assignment to system

| | Original maze assignment (2.11) | This component | Why the change was needed |
|---|---|---|---|
| State | a cell `(row, col)` | a set of facts that are true | the work is a set of done steps, not a position |
| Neighbours | the 4 open cells around a cell | steps whose preconditions hold | dependencies such as "snapshot before delete" come from the resource graph |
| Step cost | 1 per move | minutes per step | steps take different times; batch steps make costs differ |
| Goal | reach the cell marked E | all goal facts true | there is no single goal cell |
| Heuristic | Manhattan distance | h2: cheapest minutes per missing fact, per group | needs a lower bound on minutes, not on distance |
| Algorithms | BFS, DFS, A* | BFS, UCS, A* (DFS dropped) | UCS is the fair uninformed baseline when costs differ; DFS gives no cost guarantee |
| Output | the maze with `*` on the path | the list of steps with total minutes and C$ | the analyst needs a work list |
| Kept the same | frontier loop, `came_from`, `explored`, `max_frontier`, tie-break on smaller h, skip outdated heap entries | | |

## How to run

From the repo root:

| Command | What it does |
|---|---|
| `python -m search_module.run_search` | Runs Search on every fix in the planner's plan and prints the step lists |
| `python -m search_module.run_search --sample` | The same on the planner's sample accounts A to F (demo Knowledge Base) |
| `python -m search_module.run_search --compare` | Also runs A* with h1, UCS and BFS on each fix |
| `python -m search_module.run_search --json` | Prints the `SearchResult` list as JSON |
| `python -m search_module.run_search --account A028` | One fix in one of the 400 accounts, with all algorithms (good for the demo) |
| Open `search_module/search_demo.ipynb` | The same results step by step, with a chart (outputs are saved in the notebook) |
| `python -m search_module.evaluate_search` | The evaluation above; writes `results/search_evaluation.txt` |
| `python -m pytest tests/test_search.py -v` | 19 tests: KB → Search, Planning → Search (on the real plan at 6, 10 and 14 hours), and the search itself |

`run_search` calls the real planner (`planning_module.make_plan`) on `data/planner_risks.json`, the same way `run_system.py` does.

To add Search to `run_system.py` (owner: Rabiat), step 4 only needs:

```python
from search_module.run_search import run_plan
search_results = run_plan(plan, kb)   # one SearchResult per fix step
```

Search reads `kb.resource_graph(account_id)` itself, because it needs the links between resources (which disk is attached to which VM), not only the target list.

## Limits

- Step minutes are our assumptions, not measured times.
- A resource the KB could not check is only *inspected*; Search does not guess whether it is idle. If an inspection finds an idle VM, Search has to be run again.
- Minutes found by Search are not fed back into the planner's analyst hours (they are kept separate for now).
- All account data is synthetic.

## Files

| File | Purpose |
|---|---|
| `search_demo.ipynb` | Demo notebook with saved output: the plan, Search on every fix, A028 close-up, batch steps, heuristic check, evaluation chart |
| `search.py` | BFS, UCS and A*, adapted from my `maze_solvers.py` |
| `resource_steps.py` | Builds the search problem from a planned fix and the KB's resource graph; step times; heuristics |
| `run_search.py` | Planning → Search hand-off, `SearchResult` contract, command line |
| `evaluate_search.py` | A* compared with UCS and BFS, plus the scaling test |
| `../tests/test_search.py` | Tests |
