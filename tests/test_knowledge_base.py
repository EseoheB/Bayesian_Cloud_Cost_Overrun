"""Tests for the Knowledge Base and its hand-offs to the BN and Search."""
import csv
import json
from pathlib import Path

import pytest

from bayes_module.assess import assess_account
from bayes_module.inference import NODE_STATES
from knowledge_base import CloudKnowledgeBase, EVIDENCE_NODES
from knowledge_base.engine import KnowledgeBase, Rule
from knowledge_base.inventory_gen import generate

ROOT = Path(__file__).resolve().parent.parent
CSV_COLUMNS = {
    "TrafficSpike": "traffic_spike",
    "AutoscalingMisconfigured": "autoscaling_misconfigured",
    "IdleOrphanedResources": "idle_orphaned_resources",
    "CommitmentCoverage": "commitment_coverage",
    "GenAIWorkloadRunning": "genai_workload_running",
    "CostAnomalyAlert": "cost_anomaly_alert",
    "ForecastVariance": "forecast_variance",
}


@pytest.fixture(scope="module")
def kb():
    return CloudKnowledgeBase(generate())


@pytest.fixture(scope="module")
def demo():
    return CloudKnowledgeBase.demo()


@pytest.fixture(scope="module")
def csv_rows():
    with open(ROOT / "data" / "accounts.csv", newline="", encoding="utf-8") as f:
        return {r["account_id"]: r for r in csv.DictReader(f)}


def _account(**kw):
    base = {"account_id": "X", "monthly_bill": 10000, "connected": ["billing"],
            "billing": {"services": ["Compute"], "run_rate_rise_pct": 0,
                        "forecast_revision_pct": 0}, "resources": []}
    base.update(kw)
    return CloudKnowledgeBase({"accounts": [base]})


# ---------------- rule engine ----------------
def test_engine_chains_and_inherits():
    k = KnowledgeBase()
    k.tell("type", "d1", "disk")
    k.tell("subclass_of", "disk", "storage")
    k.tell("subclass_of", "storage", "resource")
    k.add_rules([
        Rule("t", [("type", "?r", "?c")], [("is_a", "?r", "?c")]),
        Rule("up", [("is_a", "?r", "?a"), ("subclass_of", "?a", "?b")],
             [("is_a", "?r", "?b")]),
    ])
    k.forward_chain()
    assert ("is_a", "d1", "resource") in k


def test_engine_negation_as_failure_is_stratified():
    k = KnowledgeBase()
    k.tell("disk", "d1")
    k.tell("disk", "d2")
    k.tell("link", "d2", "vm")
    k.add_rules([
        Rule("derive_link", [("link", "?d", "?v")], [("attached", "?d")]),
        Rule("orphan", [("disk", "?d")], [("orphan", "?d")],
             unless=[("attached", "?d")], layer=1),
    ])
    k.forward_chain()
    assert ("orphan", "d1") in k
    assert ("orphan", "d2") not in k


def test_engine_explains_derived_facts():
    k = KnowledgeBase()
    k.tell("cpu", "vm1", 2.0, source="metrics")
    k.add_rules([Rule("idle", [("cpu", "?r", "?c")], [("idle", "?r")],
                      test=lambda b: b["?c"] < 5, test_text="cpu < 5")])
    k.forward_chain()
    text = "\n".join(k.explain(("idle", "vm1")))
    assert "rule: idle" in text and "cpu < 5" in text and "metrics" in text


# ---------------- evidence contract with the BN ----------------
def test_evidence_names_match_bn():
    for node, states in EVIDENCE_NODES.items():
        assert list(NODE_STATES[node]) == states
    assert "MonthlyCostOverrun" not in EVIDENCE_NODES


def test_every_evidence_value_is_valid(kb):
    for a, ev in kb.all_evidence().items():
        for node, state in ev.items():
            assert state in NODE_STATES[node], (a, node, state)


def test_kb_agrees_with_csv_wherever_it_decides(kb, csv_rows):
    """The KB may leave a node unknown, but must never get one wrong."""
    for a, ev in kb.all_evidence().items():
        for node, state in ev.items():
            assert state == csv_rows[a][CSV_COLUMNS[node]], (a, node)


def test_signals_always_known_and_some_causes_unknown(kb):
    evs = kb.all_evidence()
    assert all({"CostAnomalyAlert", "ForecastVariance", "GenAIWorkloadRunning"}
               <= set(ev) for ev in evs.values())
    assert any(len(ev) < 7 for ev in evs.values())


def test_no_answer_leaks_into_the_kb():
    leaked = "actual_overrun" in json.dumps(generate())
    assert not leaked


def test_assess_account_accepts_kb_evidence(kb):
    for a in kb.accounts():
        r = assess_account(kb.evidence(a), kb.monthly_bill(a), a)
        assert 0 <= r["p_overrun"] <= 1


def test_demo_evidence_matches_planner_sample(demo):
    with open(ROOT / "tests" / "fixtures" / "sample_risks.json", encoding="utf-8") as f:
        sample = json.load(f)
    for acc in sample["accounts"]:
        assert demo.evidence(acc["account_id"]) == acc["evidence"]
        assert demo.monthly_bill(acc["account_id"]) == acc["monthly_bill"]


# ---------------- individual rules ----------------
def test_idle_vm_rule():
    kb = _account(connected=["billing", "inventory", "utilization_metrics"],
                  resources=[{"id": "v1", "type": "vm", "cpu_avg_14d": 2.0}])
    assert kb.evidence("X")["IdleOrphanedResources"] == "Yes"
    assert kb.fix_targets("X")["remove_idle"] == ["v1"]


def test_busy_vm_with_full_data_gives_no():
    kb = _account(connected=["billing", "inventory", "utilization_metrics"],
                  resources=[{"id": "v1", "type": "vm", "cpu_avg_14d": 40.0}])
    assert kb.evidence("X")["IdleOrphanedResources"] == "No"


def test_missing_metrics_leave_idle_unknown():
    kb = _account(connected=["billing", "inventory"],
                  resources=[{"id": "v1", "type": "vm"}])
    assert "IdleOrphanedResources" not in kb.evidence("X")
    assert kb.unchecked("X")["remove_idle"] == ["v1"]


def test_unattached_disk_and_spare_ip_are_idle():
    kb = _account(connected=["billing", "inventory"], resources=[
        {"id": "d1", "type": "disk"},
        {"id": "ip1", "type": "public_ip"}])
    assert kb.evidence("X")["IdleOrphanedResources"] == "Yes"
    assert kb.fix_targets("X")["remove_idle"] == ["d1", "ip1"]


@pytest.mark.parametrize("cfg,expected", [
    ({"asg_min_size": 8, "asg_avg_in_use": 4, "asg_scale_in_enabled": True}, "Yes"),
    ({"asg_min_size": 2, "asg_avg_in_use": 4, "asg_scale_in_enabled": False}, "Yes"),
    ({"asg_min_size": 2, "asg_avg_in_use": 4, "asg_scale_in_enabled": True}, "No"),
])
def test_autoscaling_rules(cfg, expected):
    kb = _account(connected=["billing", "autoscaling_config"],
                  resources=[{"id": "g1", "type": "autoscaling_group", **cfg}])
    assert kb.evidence("X")["AutoscalingMisconfigured"] == expected


def test_genai_from_billing_or_endpoint():
    by_bill = _account(billing={"services": ["Vertex AI"], "run_rate_rise_pct": 0,
                                "forecast_revision_pct": 0})
    by_res = _account(connected=["billing", "inventory"],
                      resources=[{"id": "e1", "type": "genai_endpoint"}])
    assert by_bill.evidence("X")["GenAIWorkloadRunning"] == "Yes"
    assert by_res.evidence("X")["GenAIWorkloadRunning"] == "Yes"
    assert by_res.fix_targets("X")["cap_genai"] == ["e1"]
    assert _account().evidence("X")["GenAIWorkloadRunning"] == "No"


@pytest.mark.parametrize("rise,state", [(10.0, "Not_Fired"), (10.1, "Fired")])
def test_alert_threshold_boundary(rise, state):
    kb = _account(billing={"services": [], "run_rate_rise_pct": rise,
                           "forecast_revision_pct": 0})
    assert kb.evidence("X")["CostAnomalyAlert"] == state


def test_traffic_and_commitments():
    kb = _account(connected=["billing", "traffic_metrics", "commitments"],
                  traffic={"request_ratio": 1.5}, commitments={"coverage_pct": 40})
    ev = kb.evidence("X")
    assert ev["TrafficSpike"] == "Yes" and ev["CommitmentCoverage"] == "Low"


def test_bad_input_is_rejected():
    with pytest.raises(ValueError):
        _account(resources=[{"id": "q", "type": "spaceship"}])
    with pytest.raises(ValueError):
        _account(connected=["billing", "telepathy"])
    with pytest.raises(KeyError):
        _account().evidence("nope")


# ---------------- hand-off to Search ----------------
def test_resource_graph_for_search(demo):
    g = demo.resource_graph("E")
    assert g["nodes"]["E"]["type"] == "account"
    assert ("E", "E-disk-old", "contains") in g["edges"]
    assert ("E-disk-1", "E-vm-1", "attached_to") in g["edges"]
    assert g["nodes"]["E-disk-old"]["fix_actions"] == ["remove_idle"]
    assert "unattached_disk" in g["nodes"]["E-disk-old"]["findings"]
    assert g["fix_targets"]["remove_idle"] == ["E-disk-old"]
    assert "E-asg-1" in g["unchecked"]["fix_autoscaling"]
    assert g["nodes"]["E-disk-old"]["monthly_cost"] > 0
    json.dumps(g)  # must be plain data


def test_genai_yes_exactly_when_cap_genai_has_a_target(kb):
    """Search must always have something to cap when GenAI is running."""
    for a in kb.accounts():
        genai_yes = kb.evidence(a).get("GenAIWorkloadRunning") == "Yes"
        has_target = len(kb.fix_targets(a)["cap_genai"]) > 0
        assert genai_yes == has_target, a


def test_billed_genai_service_is_the_cap_target_when_no_endpoint():
    kb = _account(billing={"services": ["Vertex AI"], "run_rate_rise_pct": 0,
                           "forecast_revision_pct": 0})
    assert kb.fix_targets("X")["cap_genai"] == ["Vertex AI"]
    g = kb.resource_graph("X")
    assert g["nodes"]["Vertex AI"]["type"] == "billed_service"
    assert ("X", "Vertex AI", "bills") in g["edges"]


def test_endpoint_is_preferred_over_the_billed_service():
    kb = _account(connected=["billing", "inventory"],
                  billing={"services": ["Vertex AI"], "run_rate_rise_pct": 0,
                           "forecast_revision_pct": 0},
                  resources=[{"id": "e1", "type": "genai_endpoint"}])
    assert kb.fix_targets("X")["cap_genai"] == ["e1"]
