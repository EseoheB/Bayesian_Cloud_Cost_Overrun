"""
What the Knowledge Base knows about cloud costs.

This file has four parts:
  1. LIMITS     - the numbers our rules use (e.g. under 5% CPU = idle)
  2. TYPES      - the kinds of cloud resources and how they group together
  3. FIXES      - which fix solves which cause
  4. RULES      - the IF-THEN rules that turn raw data into BN evidence

All limits are our team's assumptions. Change them here and re-run the tests.
"""
from knowledge_base.engine import Rule

# ---------------- 1. LIMITS (team assumptions) ----------------
IDLE_CPU_PCT = 5.0            # VM average CPU over 14 days below this is idle
ASG_FLOOR_FACTOR = 2.0        # min size >= 2 x instances actually in use
TRAFFIC_SPIKE_RATIO = 1.3     # requests this month / 3-month baseline
LOW_COVERAGE_PCT = 60.0       # commitment coverage below this is "Low"
ALERT_RISE_PCT = 10.0         # run-rate rise that makes the anomaly alert fire
FORECAST_REVISION_PCT = 10.0  # upward forecast revision that counts as "High"

# ---------------- 2. TYPES ----------------
# (child, parent): e.g. a disk is a storage resource, which is a resource.
SUBCLASS_OF = [
    ("vm", "compute_resource"),
    ("genai_endpoint", "compute_resource"),
    ("genai_endpoint", "genai_service"),
    ("disk", "storage_resource"),
    ("public_ip", "network_resource"),
    ("load_balancer", "network_resource"),
    ("autoscaling_group", "scaling_group"),
    ("database", "data_resource"),
    ("compute_resource", "resource"),
    ("storage_resource", "resource"),
    ("network_resource", "resource"),
    ("scaling_group", "resource"),
    ("data_resource", "resource"),
    ("genai_service", "resource"),
]

RESOURCE_TYPES = ["vm", "genai_endpoint", "disk", "public_ip",
                  "load_balancer", "autoscaling_group", "database"]

# Billed services that count as GenAI workloads.
GENAI_SERVICES = ["Amazon Bedrock", "Azure OpenAI", "Vertex AI",
                  "SageMaker Inference", "GPU Instances"]

# Where account data can come from. Not every account has every source.
# We only answer "No" when the check had all the data it needs.
# If data is missing we say nothing, and the BN estimates that node itself.
DATA_SOURCES = ["billing", "inventory", "utilization_metrics",
                "autoscaling_config", "traffic_metrics", "commitments"]

CHECK_NEEDS = {
    "idle": ["inventory", "utilization_metrics"],
    "autoscaling": ["autoscaling_config"],
    "genai": ["billing"],
}

# ---------------- 3. FIXES ----------------
# Which BN cause each planner action fixes, and which causes we cannot fix.
FIX_CATALOG = {
    "remove_idle": {"cause": "IdleOrphanedResources", "p_causes_key": "idle"},
    "fix_autoscaling": {"cause": "AutoscalingMisconfigured",
                        "p_causes_key": "autoscaling"},
    "cap_genai": {"cause": "GenAIWorkloadRunning", "p_causes_key": "genai"},
}
NOT_FIXABLE = {
    "TrafficSpike": "real customer demand, not waste",
    "CommitmentCoverage": "a 1 to 3 year purchase decision for finance",
}


def background_facts():
    """Facts that are true for every account."""
    facts = [("subclass_of", c, p) for c, p in SUBCLASS_OF]
    facts += [("service_category", s, "genai") for s in GENAI_SERVICES]
    for check, sources in CHECK_NEEDS.items():
        facts += [("check_needs", check, s) for s in sources]
    for action, info in FIX_CATALOG.items():
        facts.append(("fixes_cause", action, info["cause"]))
    for cause, reason in NOT_FIXABLE.items():
        facts.append(("not_fixable", cause, reason))
    return facts


def _ev(node, state):
    return ("evidence", "?a", node, state)


# ---------------- 4. RULES ----------------
def rules():
    R = []

    # ---- Layer 0: what type is each resource, and which numbers cross a limit ----
    R.append(Rule("type_is_class", [("type", "?r", "?c")],
                  [("is_a", "?r", "?c")],
                  description="A resource belongs to its own type."))
    R.append(Rule("class_inheritance",
                  [("is_a", "?r", "?c1"), ("subclass_of", "?c1", "?c2")],
                  [("is_a", "?r", "?c2")],
                  description="Membership is inherited up the hierarchy."))
    R.append(Rule("idle_vm",
                  [("is_a", "?r", "vm"), ("cpu_avg_14d", "?r", "?cpu")],
                  [("idle_resource", "?r"), ("finding", "?r", "idle_vm")],
                  test=lambda b: b["?cpu"] < IDLE_CPU_PCT,
                  test_text=f"14-day average CPU < {IDLE_CPU_PCT}%"))
    R.append(Rule("asg_floor_too_high",
                  [("is_a", "?g", "autoscaling_group"),
                   ("asg_min_size", "?g", "?min"),
                   ("asg_avg_in_use", "?g", "?use")],
                  [("misconfigured", "?g"),
                   ("finding", "?g", "min_size_far_above_use")],
                  test=lambda b: b["?min"] >= ASG_FLOOR_FACTOR * b["?use"],
                  test_text=f"min size >= {ASG_FLOOR_FACTOR} x instances in use"))
    R.append(Rule("asg_no_scale_in",
                  [("is_a", "?g", "autoscaling_group"),
                   ("asg_scale_in_enabled", "?g", False)],
                  [("misconfigured", "?g"), ("finding", "?g", "scale_in_disabled")]))
    R.append(Rule("genai_endpoint_running",
                  [("is_a", "?r", "genai_service"), ("belongs_to", "?r", "?a")],
                  [("genai_running", "?a")]))
    R.append(Rule("genai_billed",
                  [("billed_service", "?a", "?s"),
                   ("service_category", "?s", "genai")],
                  [("genai_running", "?a")]))
    R.append(Rule("alert_fired", [("run_rate_rise_pct", "?a", "?x")],
                  [("signal", "?a", "CostAnomalyAlert", "Fired")],
                  test=lambda b: b["?x"] > ALERT_RISE_PCT,
                  test_text=f"run-rate rise > {ALERT_RISE_PCT}%"))
    R.append(Rule("alert_not_fired", [("run_rate_rise_pct", "?a", "?x")],
                  [("signal", "?a", "CostAnomalyAlert", "Not_Fired")],
                  test=lambda b: b["?x"] <= ALERT_RISE_PCT,
                  test_text=f"run-rate rise <= {ALERT_RISE_PCT}%"))
    R.append(Rule("forecast_high", [("forecast_revision_pct", "?a", "?x")],
                  [("signal", "?a", "ForecastVariance", "High")],
                  test=lambda b: b["?x"] > FORECAST_REVISION_PCT,
                  test_text=f"forecast revised up > {FORECAST_REVISION_PCT}%"))
    R.append(Rule("forecast_normal", [("forecast_revision_pct", "?a", "?x")],
                  [("signal", "?a", "ForecastVariance", "Normal")],
                  test=lambda b: b["?x"] <= FORECAST_REVISION_PCT,
                  test_text=f"forecast revised up <= {FORECAST_REVISION_PCT}%"))
    R.append(Rule("traffic_spike", [("request_ratio", "?a", "?x")],
                  [("signal", "?a", "TrafficSpike", "Yes")],
                  test=lambda b: b["?x"] >= TRAFFIC_SPIKE_RATIO,
                  test_text=f"requests >= {TRAFFIC_SPIKE_RATIO} x baseline"))
    R.append(Rule("no_traffic_spike", [("request_ratio", "?a", "?x")],
                  [("signal", "?a", "TrafficSpike", "No")],
                  test=lambda b: b["?x"] < TRAFFIC_SPIKE_RATIO,
                  test_text=f"requests < {TRAFFIC_SPIKE_RATIO} x baseline"))
    R.append(Rule("coverage_low", [("commitment_coverage_pct", "?a", "?x")],
                  [("signal", "?a", "CommitmentCoverage", "Low")],
                  test=lambda b: b["?x"] < LOW_COVERAGE_PCT,
                  test_text=f"commitment coverage < {LOW_COVERAGE_PCT}%"))
    R.append(Rule("coverage_high", [("commitment_coverage_pct", "?a", "?x")],
                  [("signal", "?a", "CommitmentCoverage", "High")],
                  test=lambda b: b["?x"] >= LOW_COVERAGE_PCT,
                  test_text=f"commitment coverage >= {LOW_COVERAGE_PCT}%"))

    # ---- Layer 1: things that are wrong because something is MISSING ----
    # (a disk attached to nothing, an IP used by nothing)
    R.append(Rule("unattached_disk", [("is_a", "?d", "disk")],
                  [("idle_resource", "?d"), ("finding", "?d", "unattached_disk")],
                  unless=[("attached_to", "?d", "?x")], layer=1))
    R.append(Rule("unassociated_ip", [("is_a", "?ip", "public_ip")],
                  [("idle_resource", "?ip"),
                   ("finding", "?ip", "unassociated_ip")],
                  unless=[("associated_with", "?ip", "?x")], layer=1))

    # Resources that could hold a cause but could not be checked because the
    # data was missing. Search can inspect these; they are never evidence.
    R.append(Rule("vm_not_checked",
                  [("is_a", "?r", "vm"), ("belongs_to", "?r", "?a")],
                  [("unchecked", "?a", "remove_idle", "?r")],
                  unless=[("cpu_avg_14d", "?r", "?x")], layer=1,
                  description="VM with no utilization data"))
    R.append(Rule("asg_not_checked",
                  [("is_a", "?g", "autoscaling_group"), ("belongs_to", "?g", "?a")],
                  [("unchecked", "?a", "fix_autoscaling", "?g")],
                  unless=[("asg_min_size", "?g", "?x")], layer=1,
                  description="Autoscaling group with no configuration data"))
    R.append(Rule("has_genai_endpoint",
                  [("is_a", "?r", "genai_service"), ("belongs_to", "?r", "?a")],
                  [("has_genai_endpoint", "?a")], layer=1,
                  description="The account has its own GenAI endpoint"))

    # ---- Layer 2: move resource problems up to the account ----
    R.append(Rule("account_has_idle",
                  [("idle_resource", "?r"), ("belongs_to", "?r", "?a")],
                  [("has_idle", "?a"), ("fix_target", "?a", "remove_idle", "?r")],
                  layer=2))
    R.append(Rule("account_has_bad_asg",
                  [("misconfigured", "?g"), ("belongs_to", "?g", "?a")],
                  [("has_misconfigured_asg", "?a"),
                   ("fix_target", "?a", "fix_autoscaling", "?g")],
                  layer=2))
    R.append(Rule("genai_cap_target",
                  [("is_a", "?r", "genai_service"), ("belongs_to", "?r", "?a")],
                  [("fix_target", "?a", "cap_genai", "?r")], layer=2))
    # If GenAI is only seen on the bill (no endpoint in the inventory),
    # the billed GenAI service itself is what cap_genai should limit.
    R.append(Rule("genai_billed_cap_target",
                  [("billed_service", "?a", "?s"),
                   ("service_category", "?s", "genai")],
                  [("fix_target", "?a", "cap_genai", "?s")],
                  unless=[("has_genai_endpoint", "?a")], layer=2,
                  description="Cap the billed GenAI service when there is "
                              "no endpoint to cap"))
    for check, sources in CHECK_NEEDS.items():
        R.append(Rule(f"check_complete_{check}",
                      [("account", "?a")] +
                      [("connected", "?a", s) for s in sources],
                      [("check_complete", "?a", check)], layer=2,
                      description=f"{check} check has all the data it needs: "
                                  + ", ".join(sources)))

    # ---- Layer 3: write the answers the Bayesian Network needs ----
    R.append(Rule("ev_idle_yes", [("has_idle", "?a")],
                  [_ev("IdleOrphanedResources", "Yes")], layer=3))
    R.append(Rule("ev_idle_no", [("check_complete", "?a", "idle")],
                  [_ev("IdleOrphanedResources", "No")],
                  unless=[("has_idle", "?a")], layer=3))
    R.append(Rule("ev_asg_yes", [("has_misconfigured_asg", "?a")],
                  [_ev("AutoscalingMisconfigured", "Yes")], layer=3))
    R.append(Rule("ev_asg_no", [("check_complete", "?a", "autoscaling")],
                  [_ev("AutoscalingMisconfigured", "No")],
                  unless=[("has_misconfigured_asg", "?a")], layer=3))
    R.append(Rule("ev_genai_yes", [("genai_running", "?a")],
                  [_ev("GenAIWorkloadRunning", "Yes")], layer=3))
    R.append(Rule("ev_genai_no", [("check_complete", "?a", "genai")],
                  [_ev("GenAIWorkloadRunning", "No")],
                  unless=[("genai_running", "?a")], layer=3))
    R.append(Rule("ev_signal", [("signal", "?a", "?node", "?state")],
                  [("evidence", "?a", "?node", "?state")], layer=3))
    return R
