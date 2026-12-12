import csv
from pathlib import Path

from bayes_module.assess import assess_account
from bayes_module.inference import query
from bayes_module.decision import REVIEW_COST, OVERRUN_SHARE
from knowledge_base import CloudKnowledgeBase

DATA = Path(__file__).resolve().parent.parent / "data" / "accounts.csv"

COLUMN_TO_NODE = {
    "traffic_spike": "TrafficSpike",
    "autoscaling_misconfigured": "AutoscalingMisconfigured",
    "idle_orphaned_resources": "IdleOrphanedResources",
    "commitment_coverage": "CommitmentCoverage",
    "genai_workload_running": "GenAIWorkloadRunning",
    "cost_anomaly_alert": "CostAnomalyAlert",
    "forecast_variance": "ForecastVariance",
}

SIGNAL_COLUMNS = ["cost_anomaly_alert", "forecast_variance"]


# The planner fixes these two causes. In real life nobody knows
# them up front, so the observable setting hides them.
HIDDEN_NODES = ["IdleOrphanedResources", "AutoscalingMisconfigured"]


def load_accounts():
    with DATA.open("r", newline="", encoding="utf-8") as file:
        reader = csv.DictReader(file)
        accounts = list(reader)

    for account in accounts:
        account["monthly_bill"] = float(account["monthly_bill"])

    return accounts


def signal_evidence(account):
    return {
        COLUMN_TO_NODE[column]: account[column]
        for column in SIGNAL_COLUMNS
    }


def full_evidence(account):
    return {
        node: account[column]
        for column, node in COLUMN_TO_NODE.items()
    }


def observable_evidence(account):
    """Everything we know about an account except the hidden causes."""
    return {
        node: state
        for node, state in full_evidence(account).items()
        if node not in HIDDEN_NODES
    }


_KB = None


def kb_evidence(account):
    """What the Knowledge Base says about an account (loaded once)."""
    global _KB
    if _KB is None:
        _KB = CloudKnowledgeBase.from_file()
    return _KB.evidence(account["account_id"])


# Each strategy takes one account and returns True (review) or False.
STRATEGIES = {
    "Never review": lambda account: False,

    "Review every account": lambda account: True,

    "Alert only": lambda account:
        account["cost_anomaly_alert"] == "Fired",

    "Model fixed C$1,000 (signals)": lambda account:
        query(
            "MonthlyCostOverrun",
            signal_evidence(account)
        )["Yes"] > 0.125,

    "Model fixed C$1,000 (all evidence)": lambda account:
        query(
            "MonthlyCostOverrun",
            full_evidence(account)
        )["Yes"] > 0.125,

    "Model scaled (signals)": lambda account:
        assess_account(
            signal_evidence(account),
            account["monthly_bill"]
        )["flag"],

    "Model scaled (observable evidence)": lambda account:
        assess_account(
            observable_evidence(account),
            account["monthly_bill"]
        )["flag"],

    "Model scaled (KB evidence)": lambda account:
        assess_account(
            kb_evidence(account),
            account["monthly_bill"]
        )["flag"],

    "Model scaled (all evidence)": lambda account:
        assess_account(
            full_evidence(account),
            account["monthly_bill"]
        )["flag"],
}


def score(strategy, accounts):
    reviews = 0
    missed = 0
    unneeded = 0
    total_cost = 0.0

    for account in accounts:
        review = strategy(account)
        overran = account["actual_overrun"] == "Yes"

        if review:
            reviews += 1
            total_cost += REVIEW_COST

            if not overran:
                unneeded += 1

        elif overran:
            missed += 1
            total_cost += OVERRUN_SHARE * account["monthly_bill"]

    return {
        "reviews": reviews,
        "missed": missed,
        "unneeded": unneeded,
        "total_cost": total_cost,
    }


def print_results():
    accounts = load_accounts()

    def print_table(group_name, group_accounts):
        print(f"\n{group_name} ({len(group_accounts)} accounts)")

        print(
            f"{'Strategy':<38}"
            f"{'Reviews':>10}"
            f"{'Missed':>10}"
            f"{'Unneeded':>12}"
            f"{'Total cost':>16}"
        )
        print("-" * 86)

        for name, strategy in STRATEGIES.items():
            result = score(strategy, group_accounts)
            cost_text = f"C${result['total_cost']:,.0f}"

            print(
                f"{name:<38}"
                f"{result['reviews']:>10}"
                f"{result['missed']:>10}"
                f"{result['unneeded']:>12}"
                f"{cost_text:>16}"
            )

    # Overall results
    print_table("Overall results", accounts)

    # Split accounts by monthly bill
    small = [
        account for account in accounts
        if account["monthly_bill"] < 5000
    ]

    medium = [
        account for account in accounts
        if 5000 <= account["monthly_bill"] <= 25000
    ]

    large = [
        account for account in accounts
        if account["monthly_bill"] > 25000
    ]

    # Results by account size
    print_table("Small accounts (below C$5,000)", small)
    print_table("Medium accounts (C$5,000 to C$25,000)", medium)
    print_table("Large accounts (above C$25,000)", large)


if __name__ == "__main__":
    print_results()