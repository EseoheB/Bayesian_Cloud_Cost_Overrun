# Qiduo (Cloris) Chen | AAI6600 Applied AI | Final Group Project: Integrated AI Decision System | Search component | December 2026
"""
resource_steps.py
Turns one planned fix into a search problem (owner: Qiduo Chen).

Input:  one PlannedAction from the planner (e.g. remove_idle in account A)
        + that account's resource graph from the Knowledge Base.
Output: a SearchProblem that the algorithms in search.py can solve.

The problem is written STRIPS-style:
    - a state is the set of facts that are true, e.g. ("snapshot", "disk-1")
    - a step has preconditions (facts it needs), effects (facts it adds)
      and a cost in minutes
    - the goal is a set of facts, e.g. every idle resource ("deleted", r)

Why batch steps matter: if every resource could only be handled one step at
a time, every order would cost the same and there would be nothing to
optimise. Batch steps (e.g. decommission a VM together with its disks, or
clean up all orphaned disks with one script) cost less per resource when
there are several resources, but more when there is only one. The search
has to work out which mix of single and batch steps is cheapest.
"""
from dataclasses import dataclass, field, replace

# ---------------------------------------------------------------------------
# Step times in minutes. These are our team's assumptions (an engineer doing
# the work through the cloud console or a script). Change them here.
# ---------------------------------------------------------------------------
MINUTES = {
    # single-resource steps
    "snapshot_disk": 10,      # safety copy before any disk is deleted
    "detach_disk": 3,
    "delete_disk": 2,
    "delete_vm": 5,
    "release_ip": 3,
    "inspect_vm": 8,          # look up CPU metrics for one VM by hand
    "read_asg_config": 6,
    "review_scaling_policy": 10,
    "lower_min_size": 5,
    "enable_scale_in": 5,
    "set_genai_quota": 6,     # quota on one GenAI endpoint
    # batch steps: a fixed set-up time + a time per resource
    "decommission_vm_base": 12,       # snapshot + terminate VM with its disks
    "decommission_vm_per_disk": 3,
    "clean_orphan_disks_base": 8,     # one script: snapshot + delete all
    "clean_orphan_disks_per_disk": 6,
    "release_all_spare_ips": 5,
    "enable_monitoring": 15,          # turn on metrics, inspects every VM
    "apply_asg_template": 18,         # review + fix every ASG setting at once
    "cap_all_genai": 14,              # one account-wide GenAI spending cap
}

ENGINEER_RATE = 62.50   # C$ per hour, same as the planner and the BN report

ACTIONS = ("remove_idle", "fix_autoscaling", "cap_genai")


@dataclass(frozen=True)
class Step:
    """One thing an engineer can do. Frozen so it can sit inside a path."""
    name: str                  # e.g. "snapshot_disk A004-disk-6"
    minutes: int
    pre: frozenset = frozenset()
    add: frozenset = frozenset()
    group: str = ""            # the resource group the step works on

    def __str__(self):
        return f"{self.name} ({self.minutes} min)"


@dataclass
class SearchProblem:
    account_id: str
    action: str
    steps: list
    goal: frozenset
    start: frozenset = frozenset()
    notes: list = field(default_factory=list)

    def is_goal(self, state):
        return self.goal <= state

    def neighbors(self, state):
        """Every step whose preconditions hold and that still adds something.

        Plays the role of get_neighbors(grid, cell) in the maze version.
        """
        for step in self.steps:
            if step.pre <= state and not step.add <= state:
                yield state | step.add, step, step.minutes

    # ---- heuristics ------------------------------------------------------
    def _rates(self):
        """Cheapest minutes per goal fact, overall and inside each group.

        A batch step's minutes are divided by the number of goal facts it
        adds. Every step works on one group only (one idle VM and its disks,
        the orphaned disks, the spare IPs, the unchecked VMs, ...).
        """
        if not hasattr(self, "_cache"):
            overall, by_group, fact_group = float("inf"), {}, {}
            for s in self.steps:
                k = len(s.add & self.goal)
                if not k:
                    continue
                rate = s.minutes / k
                overall = min(overall, rate)
                by_group[s.group] = min(by_group.get(s.group, rate), rate)
                for fact in s.add & self.goal:
                    fact_group[fact] = s.group
            self._cache = (0 if overall == float("inf") else overall,
                           by_group, fact_group)
        return self._cache

    def heuristic_simple(self, state):
        """h1 = (goal facts still missing) x (cheapest minutes per goal fact
        of ANY step). This is the heuristic in the planning team's design.

        Admissible: every missing goal fact must still be added by some step,
        and no step adds a goal fact for less than the cheapest rate.
        Consistent: a step that adds k goal facts costs at least k x the
        cheapest rate, and h1 drops by exactly k x that rate.
        """
        return len(self.goal - state) * self._rates()[0]

    def heuristic(self, state):
        """h2 = sum over missing goal facts of the cheapest rate INSIDE the
        fact's own group. Used by A* by default.

        Admissible: a step only adds facts of its own group, so the missing
        facts of group G can only be added by steps of G, and those steps
        cost at least (missing facts of G) x (cheapest rate in G). Adding the
        groups up never overestimates the real remaining cost.
        Consistent: a step of group G that adds k goal facts costs at least
        k x rate(G), and h2 drops by exactly k x rate(G).
        h2 >= h1 for every state (each group rate >= the overall rate), so
        A* with h2 never expands more states than A* with h1.
        """
        _, by_group, fact_group = self._rates()
        return sum(by_group[fact_group[f]] for f in self.goal - state)


# ---------------------------------------------------------------------------
# Building the problem from the Knowledge Base's resource graph
# ---------------------------------------------------------------------------
def _attached_disks(graph, vm):
    return sorted(src for src, dst, kind in graph["edges"]
                  if kind == "attached_to" and dst == vm)


def _remove_idle_steps(graph, targets, unchecked):
    nodes = graph["nodes"]
    steps, goal = [], set()
    idle_vms = [r for r in targets if nodes[r]["type"] == "vm"]
    orphan_disks = [r for r in targets if nodes[r]["type"] == "disk"]
    spare_ips = [r for r in targets if nodes[r]["type"] == "public_ip"]

    # Idle VMs: the VM and the disks attached to it must all go.
    for vm in idle_vms:
        disks = _attached_disks(graph, vm)
        goal.add(("deleted", vm))
        for d in disks:
            goal.add(("deleted", d))
            steps.append(Step(f"snapshot_disk {d}", MINUTES["snapshot_disk"],
                              add=frozenset({("snapshot", d)})))
            steps.append(Step(f"detach_disk {d} from {vm}", MINUTES["detach_disk"],
                              add=frozenset({("detached", d)})))
            steps.append(Step(f"delete_disk {d}", MINUTES["delete_disk"],
                              pre=frozenset({("snapshot", d), ("detached", d)}),
                              add=frozenset({("deleted", d)})))
        steps.append(Step(f"delete_vm {vm}", MINUTES["delete_vm"],
                          pre=frozenset(("detached", d) for d in disks),
                          add=frozenset({("deleted", vm)})))
        batch_add = {("deleted", vm)}
        for d in disks:
            batch_add |= {("snapshot", d), ("detached", d), ("deleted", d)}
        steps.append(Step(f"decommission_vm {vm} with {len(disks)} disk(s)",
                          MINUTES["decommission_vm_base"]
                          + MINUTES["decommission_vm_per_disk"] * len(disks),
                          add=frozenset(batch_add)))

    # Orphaned disks: snapshot first, then delete; or one script for all.
    for d in orphan_disks:
        goal.add(("deleted", d))
        steps.append(Step(f"snapshot_disk {d}", MINUTES["snapshot_disk"],
                          add=frozenset({("snapshot", d)})))
        steps.append(Step(f"delete_disk {d}", MINUTES["delete_disk"],
                          pre=frozenset({("snapshot", d)}),
                          add=frozenset({("deleted", d)})))
    if orphan_disks:
        add = set()
        for d in orphan_disks:
            add |= {("snapshot", d), ("deleted", d)}
        steps.append(Step(f"clean_orphan_disks ({len(orphan_disks)} disks)",
                          MINUTES["clean_orphan_disks_base"]
                          + MINUTES["clean_orphan_disks_per_disk"] * len(orphan_disks),
                          add=frozenset(add)))

    # Spare public IPs: release one by one, or all at once.
    for ip in spare_ips:
        goal.add(("released", ip))
        steps.append(Step(f"release_ip {ip}", MINUTES["release_ip"],
                          add=frozenset({("released", ip)})))
    if spare_ips:
        steps.append(Step(f"release_all_spare_ips ({len(spare_ips)} IPs)",
                          MINUTES["release_all_spare_ips"],
                          add=frozenset(("released", ip) for ip in spare_ips)))

    # VMs the KB could not check (no CPU data): inspect them, one by one or
    # by turning on monitoring for the whole account.
    for vm in unchecked:
        goal.add(("inspected", vm))
        steps.append(Step(f"inspect_vm {vm}", MINUTES["inspect_vm"],
                          add=frozenset({("inspected", vm)})))
    if unchecked:
        steps.append(Step(f"enable_monitoring ({len(unchecked)} VMs)",
                          MINUTES["enable_monitoring"],
                          add=frozenset(("inspected", vm) for vm in unchecked)))
    return steps, goal


def _fix_autoscaling_steps(graph, targets, unchecked):
    nodes = graph["nodes"]
    steps, goal = [], set()
    for g in targets:
        findings = nodes[g]["findings"]
        needed = set()
        steps.append(Step(f"review_scaling_policy {g}",
                          MINUTES["review_scaling_policy"],
                          add=frozenset({("reviewed", g)})))
        if "min_size_far_above_use" in findings:
            needed.add(("min_size_fixed", g))
            steps.append(Step(f"lower_min_size {g}", MINUTES["lower_min_size"],
                              pre=frozenset({("reviewed", g)}),
                              add=frozenset({("min_size_fixed", g)})))
        if "scale_in_disabled" in findings:
            needed.add(("scale_in_enabled", g))
            steps.append(Step(f"enable_scale_in {g}", MINUTES["enable_scale_in"],
                              pre=frozenset({("reviewed", g)}),
                              add=frozenset({("scale_in_enabled", g)})))
        goal |= needed
        steps.append(Step(f"apply_asg_template {g}", MINUTES["apply_asg_template"],
                          add=frozenset(needed | {("reviewed", g)})))
    for g in unchecked:
        goal.add(("inspected", g))
        steps.append(Step(f"read_asg_config {g}", MINUTES["read_asg_config"],
                          add=frozenset({("inspected", g)})))
    return steps, goal


def _cap_genai_steps(graph, targets, unchecked):
    steps, goal = [], set()
    for r in targets:
        goal.add(("capped", r))
        steps.append(Step(f"set_genai_quota {r}", MINUTES["set_genai_quota"],
                          add=frozenset({("capped", r)})))
    if targets:
        steps.append(Step(f"cap_all_genai ({len(targets)} endpoints)",
                          MINUTES["cap_all_genai"],
                          add=frozenset(("capped", r) for r in targets)))
    return steps, goal


BUILDERS = {"remove_idle": _remove_idle_steps,
            "fix_autoscaling": _fix_autoscaling_steps,
            "cap_genai": _cap_genai_steps}


def _label_groups(steps):
    """Put steps that share any fact into the same group (union-find).

    E.g. snapshot_disk d, delete_disk d and decommission_vm v (which also
    deletes d) end up in one group. No step then adds facts of two groups,
    which is what the grouped heuristic needs.
    """
    parent = {}

    def find(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for step in steps:
        facts = list(step.pre | step.add)
        for fact in facts[1:]:
            parent[find(fact)] = find(facts[0])
    return [replace(s, group=str(find(next(iter(s.add))))) for s in steps]


def build_problem(graph, action):
    """KB resource graph + planned action  ->  SearchProblem."""
    if action not in BUILDERS:
        raise ValueError(f"Search has no steps for action {action!r}; "
                         f"expected one of {ACTIONS}")
    targets = sorted(graph["fix_targets"].get(action, []))
    unchecked = sorted(graph["unchecked"].get(action, []))
    steps, goal = BUILDERS[action](graph, targets, unchecked)
    steps = _label_groups(steps)
    problem = SearchProblem(graph["account_id"], action, steps, frozenset(goal))
    if not targets:
        problem.notes.append("the KB confirmed no resources for this fix")
    if unchecked:
        problem.notes.append(f"{len(unchecked)} resource(s) need inspecting "
                             "because the KB had no data for them")
    return problem
