"""
CloudKnowledgeBase: the part other team members use.

Steps when it is created:
  1. Add the general cloud knowledge (types, fixes, ...)
  2. Read each account's raw data and turn it into facts
  3. Run all the rules
  4. Check that no account got two different answers for the same question

Then teammates can ask it questions:
    kb = CloudKnowledgeBase.from_file()
    kb.evidence("A001")        # answers for the Bayesian Network
    kb.explain("A001")         # how those answers were worked out
    kb.fix_targets("A001")     # which resources each fix should act on
    kb.resource_graph("A001")  # the account's resources, for Search
"""
import json
from pathlib import Path

from knowledge_base.engine import KnowledgeBase
from knowledge_base import cloud_rules
from bayes_module.inference import NODE_STATES

# The 7 questions the Bayesian Network can take as evidence, with the allowed
# answers. We copy them from the BN's own code so the names always match.
EVIDENCE_NODES = {
    node: list(NODE_STATES[node]) for node in [
        "TrafficSpike", "AutoscalingMisconfigured", "IdleOrphanedResources",
        "CommitmentCoverage", "GenAIWorkloadRunning", "CostAnomalyAlert",
        "ForecastVariance",
    ]
}

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_INVENTORY = ROOT / "data" / "kb_inventory.json"
DEMO_INVENTORY = ROOT / "data" / "kb_demo_inventory.json"

# Resource details we turn into facts, e.g. ("cpu_avg_14d", "vm-1", 2.3)
RESOURCE_DETAILS = ["monthly_cost", "cpu_avg_14d", "asg_min_size",
                    "asg_avg_in_use", "asg_scale_in_enabled", "region"]

# Links between resources, e.g. ("attached_to", "disk-1", "vm-1")
LINKS = ["attached_to", "associated_with", "member_of", "routes_to"]


class CloudKnowledgeBase:

    def __init__(self, inventory):
        self.kb = KnowledgeBase()
        self.bills = {}

        # 1. General cloud knowledge
        for fact in cloud_rules.background_facts():
            self.kb.tell(*fact, source="domain knowledge")

        # 2. Each account's raw data
        for account in inventory["accounts"]:
            self.load_account(account)

        # 3. Run the rules
        self.kb.add_rules(cloud_rules.rules())
        self.kb.forward_chain()

        # 4. Safety check
        self.check_no_contradictions()

    @classmethod
    def from_file(cls, path=DEFAULT_INVENTORY):
        """Load the 400 synthetic accounts (or another file)."""
        with open(path, encoding="utf-8") as f:
            return cls(json.load(f))

    @classmethod
    def demo(cls):
        """Load the 6 demo accounts A to F used by the planner."""
        return cls.from_file(DEMO_INVENTORY)

    # ------------------------------------------------------------------
    # Loading raw data as facts
    # ------------------------------------------------------------------
    def load_account(self, account):
        a = account["account_id"]
        if a in self.bills:
            raise ValueError(f"Account {a} appears twice")

        bill = float(account["monthly_bill"])
        self.bills[a] = bill
        self.kb.tell("account", a, source=f"inventory of {a}")
        self.kb.tell("monthly_bill", a, bill, source=f"inventory of {a}")

        # Which data sources we have for this account
        for source in account.get("connected", []):
            if source not in cloud_rules.DATA_SOURCES:
                raise ValueError(f"{a}: unknown data source '{source}'")
            self.kb.tell("connected", a, source, source=f"inventory of {a}")

        # Billing: services on the bill, spending rise, forecast change
        billing = account.get("billing", {})
        for service in billing.get("services", []):
            self.kb.tell("billed_service", a, service, source="billing export")
        if billing.get("run_rate_rise_pct") is not None:
            self.kb.tell("run_rate_rise_pct", a, float(billing["run_rate_rise_pct"]),
                         source="billing export")
        if billing.get("forecast_revision_pct") is not None:
            self.kb.tell("forecast_revision_pct", a,
                         float(billing["forecast_revision_pct"]),
                         source="billing export")

        # Traffic and commitments (only if we have that data)
        ratio = account.get("traffic", {}).get("request_ratio")
        if ratio is not None:
            self.kb.tell("request_ratio", a, float(ratio), source="traffic metrics")
        coverage = account.get("commitments", {}).get("coverage_pct")
        if coverage is not None:
            self.kb.tell("commitment_coverage_pct", a, float(coverage),
                         source="commitment report")

        # Resources: machines, disks, IPs, groups, ...
        for resource in account.get("resources", []):
            self.load_resource(a, resource)

    def load_resource(self, account_id, resource):
        r = resource["id"]
        if resource["type"] not in cloud_rules.RESOURCE_TYPES:
            raise ValueError(f"{r}: unknown resource type '{resource['type']}'")

        self.kb.tell("type", r, resource["type"], source="resource inventory")
        self.kb.tell("belongs_to", r, account_id, source="resource inventory")

        for detail in RESOURCE_DETAILS:
            if resource.get(detail) is not None:
                self.kb.tell(detail, r, resource[detail], source="resource inventory")

        for link in LINKS:
            target = resource.get(link)
            if target is not None:
                self.kb.tell(link, r, target, source="resource inventory")

    def check_no_contradictions(self):
        """An account must never get both 'Yes' and 'No' for one question."""
        answers = {}
        for _, a, node, state in self.kb.facts("evidence"):
            if answers.get((a, node), state) != state:
                raise ValueError(f"{a}: {node} is both {answers[(a, node)]} and {state}")
            answers[(a, node)] = state

    # ------------------------------------------------------------------
    # Answers for the Bayesian Network
    # ------------------------------------------------------------------
    def accounts(self):
        return sorted(self.bills)

    def monthly_bill(self, account_id):
        self.check_account(account_id)
        return self.bills[account_id]

    def evidence(self, account_id):
        """
        The evidence dictionary for assess_account.
        Questions the KB could not answer are left out.
        """
        self.check_account(account_id)
        answers = {}
        for _, a, node, state in self.kb.facts("evidence"):
            if a == account_id:
                if state not in EVIDENCE_NODES.get(node, []):
                    raise ValueError(f"Invalid evidence {node}={state}")
                answers[node] = state
        return dict(sorted(answers.items()))

    def all_evidence(self):
        return {a: self.evidence(a) for a in self.accounts()}

    def unknown_nodes(self, account_id):
        """The questions the KB left for the BN to estimate."""
        known = self.evidence(account_id)
        return [node for node in EVIDENCE_NODES if node not in known]

    def explain(self, account_id):
        """How each answer was worked out, as text."""
        answers = self.evidence(account_id)
        lines = []
        for node in EVIDENCE_NODES:
            if node in answers:
                lines += self.kb.explain(("evidence", account_id, node, answers[node]))
            else:
                lines.append(f"evidence({account_id}, {node}, ?)  [unknown: "
                             "not enough data, so the BN will estimate it]")
        return "\n".join(lines)

    # ------------------------------------------------------------------
    # Answers for Planning and Search
    # ------------------------------------------------------------------
    def fix_targets(self, account_id):
        """Resources a rule confirmed need each fix."""
        return self._resources_by_fix("fix_target", account_id)

    def unchecked(self, account_id):
        """Resources that might need a fix, but we had no data to check."""
        return self._resources_by_fix("unchecked", account_id)

    def _resources_by_fix(self, fact_name, account_id):
        self.check_account(account_id)
        result = {fix: [] for fix in cloud_rules.FIX_CATALOG}
        for _, a, fix, resource in self.kb.facts(fact_name):
            if a == account_id:
                result[fix].append(resource)
        return {fix: sorted(ids) for fix, ids in result.items()}

    def resource_graph(self, account_id):
        """
        The account's resources as a graph, for Search.

        nodes       : each resource with its type, cost and problems found
        edges       : links, e.g. ("disk-1", "vm-1", "attached_to")
                      ("bills" links the account to a billed GenAI service)
        fix_targets : resources a rule confirmed need each fix
        unchecked   : resources we could not check (missing data)
        """
        self.check_account(account_id)
        targets = self.fix_targets(account_id)
        unchecked = self.unchecked(account_id)

        # All resources in this account
        resources = sorted(r for _, r, a in self.kb.facts("belongs_to")
                           if a == account_id)

        nodes = {account_id: {"type": "account",
                              "monthly_bill": self.bills[account_id]}}
        edges = []
        for r in resources:
            nodes[r] = {
                "type": self._value("type", r),
                "classes": sorted(f[2] for f in self.kb.facts("is_a") if f[1] == r),
                "monthly_cost": self._value("monthly_cost", r),
                "cpu_avg_14d": self._value("cpu_avg_14d", r),
                "findings": sorted(f[2] for f in self.kb.facts("finding") if f[1] == r),
                "fix_actions": [fix for fix, ids in targets.items() if r in ids],
                "unchecked_for": [fix for fix, ids in unchecked.items() if r in ids],
            }
            edges.append((account_id, r, "contains"))

        # A GenAI service seen only on the bill is not a resource, but it is
        # still something cap_genai can act on, so it gets its own node.
        for service in targets["cap_genai"]:
            if service not in nodes:
                nodes[service] = {"type": "billed_service", "classes": ["genai_service"],
                                  "monthly_cost": None, "cpu_avg_14d": None,
                                  "findings": [], "fix_actions": ["cap_genai"],
                                  "unchecked_for": []}
                edges.append((account_id, service, "bills"))

        for link in LINKS:
            for _, source, target in self.kb.facts(link):
                if source in resources:
                    edges.append((source, target, link))

        return {"account_id": account_id, "nodes": nodes, "edges": sorted(edges),
                "fix_targets": targets, "unchecked": unchecked}

    def _value(self, fact_name, resource):
        """Get one value, e.g. _value("monthly_cost", "vm-1") -> 120.0"""
        for fact in self.kb.facts(fact_name):
            if fact[1] == resource:
                return fact[2]
        return None

    def check_account(self, account_id):
        if account_id not in self.bills:
            raise KeyError(f"Unknown account: {account_id}")
