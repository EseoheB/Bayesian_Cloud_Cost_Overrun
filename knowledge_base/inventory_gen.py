"""
Makes the raw data the Knowledge Base works on.

We have no real cloud data, so we make it up (synthetic data), in two files:

1. data/kb_inventory.json  -  400 accounts
   One account for each row of data/accounts.csv. The raw data agrees with
   the CSV row. Example: if the CSV says IdleOrphanedResources = Yes, we add
   an idle machine, a disk attached to nothing, or an unused IP.
   This lets us test the KB: its answers should match the CSV.

   Like in real companies, some data sources are missing for some accounts,
   so the KB can't answer every question. The BN then estimates the rest.

   We never copy the CSV's "actual_overrun" column, so the KB can't cheat.

2. data/kb_demo_inventory.json  -  6 demo accounts A to F
   Made by hand so the KB's answers equal Isuri's sample_risks.json.

Run:  python -m knowledge_base.inventory_gen
"""
import csv
import json
import random
from pathlib import Path

from knowledge_base.cloud_rules import GENAI_SERVICES

ROOT = Path(__file__).resolve().parent.parent
CSV_PATH = ROOT / "data" / "accounts.csv"
OUT_PATH = ROOT / "data" / "kb_inventory.json"
DEMO_PATH = ROOT / "data" / "kb_demo_inventory.json"

# How often each data source is available (our assumptions).
# Billing is always available.
CHANCE_CONNECTED = {
    "inventory": 0.90,            # list of resources
    "utilization_metrics": 0.75,  # CPU use of each machine
    "autoscaling_config": 0.70,   # autoscaling group settings
    "traffic_metrics": 0.80,      # number of requests
    "commitments": 0.85,          # commitment coverage report
}
NORMAL_SERVICES = ["Compute", "Block Storage", "Object Storage",
                   "Load Balancing", "Managed Database", "Data Transfer"]
REGIONS = ["ca-central-1", "ca-west-1", "us-east-1"]


def pick_data_sources(rng):
    """Randomly decide which data sources this account has."""
    sources = ["billing"]
    for source, chance in CHANCE_CONNECTED.items():
        # CPU data only exists if we have the resource list
        if source == "utilization_metrics" and "inventory" not in sources:
            continue
        if rng.random() < chance:
            sources.append(source)
    return sources


def make_account(row, rng):
    """Make the raw data for one CSV row."""
    a = row["account_id"]
    bill = float(row["monthly_bill"])
    sources = pick_data_sources(rng)
    has_inventory = "inventory" in sources
    has_cpu_data = "utilization_metrics" in sources
    has_asg_config = "autoscaling_config" in sources

    # What the CSV says is true for this account
    has_idle = row["idle_orphaned_resources"] == "Yes"
    has_bad_asg = row["autoscaling_misconfigured"] == "Yes"
    has_genai = row["genai_workload_running"] == "Yes"

    region = rng.choice(REGIONS)
    resources = []

    def add(kind, number, **details):
        """Add one resource and return its id, e.g. 'A001-vm-1'."""
        resource = {"id": f"{a}-{kind}-{number}", "type": kind, "region": region}
        for key, value in details.items():
            if value is not None:
                resource[key] = value
        resources.append(resource)
        return resource["id"]

    # Choose which kinds of idle resource to plant (if the CSV says Yes)
    planted = []
    if has_idle and has_inventory:
        kinds = ["unattached_disk", "unassociated_ip"]
        if has_cpu_data:
            kinds.append("idle_vm")
        how_many = rng.randint(1, min(2, len(kinds)))
        planted = rng.sample(kinds, how_many)

    # Autoscaling groups
    groups = []
    if has_inventory or has_asg_config:
        if has_bad_asg and has_asg_config:
            how_many = rng.randint(1, 2)
        else:
            how_many = rng.randint(0, 2)
        for i in range(1, how_many + 1):
            in_use = rng.randint(2, 8)
            settings = {}
            if has_asg_config:
                healthy = {"asg_min_size": max(1, in_use // 2),
                           "asg_avg_in_use": in_use, "asg_scale_in_enabled": True}
                settings = healthy
                if has_bad_asg and i == 1:
                    if rng.random() < 0.5:
                        # Problem 1: keeps too many machines running
                        settings = {"asg_min_size": in_use * rng.randint(2, 3),
                                    "asg_avg_in_use": in_use,
                                    "asg_scale_in_enabled": True}
                    else:
                        # Problem 2: can never scale down
                        settings = dict(healthy, asg_scale_in_enabled=False)
            groups.append(add("autoscaling_group", i, monthly_cost=0.0, **settings))

    # Machines, disks, IPs, database, GenAI endpoint
    if has_inventory:
        how_many_vms = rng.randint(2, 6)
        vms = []
        for i in range(1, how_many_vms + 1):
            cpu = round(rng.uniform(15, 80), 1) if has_cpu_data else None
            if "idle_vm" in planted and i == how_many_vms:
                cpu = round(rng.uniform(0.3, 4.5), 1)   # the idle machine
            group = rng.choice(groups) if groups and i < how_many_vms else None
            vm = add("vm", i, monthly_cost=round(bill * rng.uniform(0.04, 0.12), 2),
                     cpu_avg_14d=cpu, member_of=group)
            vms.append(vm)
            add("disk", i, monthly_cost=round(bill * rng.uniform(0.005, 0.02), 2),
                attached_to=vm)

        if "unattached_disk" in planted:
            add("disk", "orphan", monthly_cost=round(bill * rng.uniform(0.005, 0.02), 2))

        load_balancer = None
        if groups:
            load_balancer = add("load_balancer", 1, monthly_cost=round(bill * 0.01, 2),
                                routes_to=groups[0])
        add("public_ip", 1, monthly_cost=3.65, associated_with=load_balancer or vms[0])
        if "unassociated_ip" in planted:
            add("public_ip", "spare", monthly_cost=3.65)

        if rng.random() < 0.5:
            add("database", 1, monthly_cost=round(bill * rng.uniform(0.05, 0.15), 2))
        if has_genai:
            add("genai_endpoint", 1, monthly_cost=round(bill * rng.uniform(0.1, 0.3), 2))

    # The bill
    services = rng.sample(NORMAL_SERVICES, rng.randint(2, 5))
    if has_genai:
        services.append(rng.choice(GENAI_SERVICES))

    alert_fired = row["cost_anomaly_alert"] == "Fired"
    forecast_high = row["forecast_variance"] == "High"
    spending_rise = rng.uniform(10.5, 35) if alert_fired else rng.uniform(-5, 9.5)
    forecast_change = rng.uniform(10.5, 30) if forecast_high else rng.uniform(-5, 9.5)

    account = {
        "account_id": a,
        "monthly_bill": bill,
        "connected": sources,
        "billing": {
            "services": sorted(services),
            "run_rate_rise_pct": round(spending_rise, 1),
            "forecast_revision_pct": round(forecast_change, 1),
        },
        "resources": resources,
    }

    if "traffic_metrics" in sources:
        if row["traffic_spike"] == "Yes":
            ratio = rng.uniform(1.3, 2.2)
        else:
            ratio = rng.uniform(0.8, 1.25)
        account["traffic"] = {"request_ratio": round(ratio, 2)}

    if "commitments" in sources:
        if row["commitment_coverage"] == "Low":
            coverage = rng.uniform(15, 59)
        else:
            coverage = rng.uniform(60, 92)
        account["commitments"] = {"coverage_pct": round(coverage, 1)}

    return account


def generate(csv_path=CSV_PATH, seed=42):
    """Make raw data for every account in the CSV."""
    rng = random.Random(seed)
    with open(csv_path, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    return {
        "source": "Synthetic inventories built from data/accounts.csv "
                  "(seed 42). The true outcome column is left out.",
        "accounts": [make_account(row, rng) for row in rows],
    }


# ---------------------------------------------------------------------------
# The 6 demo accounts A to F
# ---------------------------------------------------------------------------
def make_demo_account(a, bill, spending_rise, forecast_change, genai_service,
                      has_orphan_disk=False):
    """
    Every demo account has the same simple setup: one autoscaling group,
    one load balancer, one IP, three machines and three disks.
    We only have billing and the resource list (no CPU data, no autoscaling
    settings), so the KB answers the alert, forecast and GenAI questions,
    and leaves the others to the BN.
    """
    region = "ca-central-1"
    resources = [
        {"id": f"{a}-asg-1", "type": "autoscaling_group", "monthly_cost": 0.0},
        {"id": f"{a}-lb-1", "type": "load_balancer",
         "monthly_cost": round(bill * 0.01, 2), "routes_to": f"{a}-asg-1"},
        {"id": f"{a}-ip-1", "type": "public_ip", "monthly_cost": 3.65,
         "associated_with": f"{a}-lb-1"},
    ]
    for i in range(1, 4):
        vm = {"id": f"{a}-vm-{i}", "type": "vm", "monthly_cost": round(bill * 0.08, 2)}
        if i < 3:
            vm["member_of"] = f"{a}-asg-1"
        resources.append(vm)
        resources.append({"id": f"{a}-disk-{i}", "type": "disk",
                          "monthly_cost": round(bill * 0.01, 2),
                          "attached_to": f"{a}-vm-{i}"})

    if has_orphan_disk:   # a disk attached to nothing
        resources.append({"id": f"{a}-disk-old", "type": "disk",
                          "monthly_cost": round(bill * 0.015, 2)})

    services = ["Block Storage", "Compute", "Load Balancing"]
    if genai_service:
        resources.append({"id": f"{a}-genai-1", "type": "genai_endpoint",
                          "monthly_cost": round(bill * 0.2, 2)})
        services.append(genai_service)

    for resource in resources:
        resource["region"] = region

    return {
        "account_id": a,
        "monthly_bill": float(bill),
        "connected": ["billing", "inventory"],
        "billing": {"services": sorted(services),
                    "run_rate_rise_pct": spending_rise,
                    "forecast_revision_pct": forecast_change},
        "resources": resources,
    }


def demo_inventory():
    #                    id   bill   rise  forecast  GenAI service
    return {
        "source": "Hand-made inventories for the planner's test accounts A to F. "
                  "The KB's evidence for these equals sample_risks.json.",
        "accounts": [
            make_demo_account("A", 20000, 18.0, 14.0, "Amazon Bedrock"),
            make_demo_account("B", 3000, 3.0, 4.0, None),
            make_demo_account("C", 12000, 15.0, 6.0, None),
            make_demo_account("D", 45000, 6.0, 16.0, "Vertex AI"),
            make_demo_account("E", 8000, 22.0, 19.0, None, has_orphan_disk=True),
            make_demo_account("F", 30000, 2.0, 5.0, "Azure OpenAI"),
        ],
    }


def main():
    for path, data in [(OUT_PATH, generate()), (DEMO_PATH, demo_inventory())]:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
        print(f"Wrote {len(data['accounts'])} accounts to {path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
