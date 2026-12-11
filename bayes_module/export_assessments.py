import json
from pathlib import Path

from bayes_module.assess import assess_account
from bayes_module.decision import REVIEW_COST, REVIEW_HOURS, OVERRUN_SHARE
from bayes_module.evaluate import load_accounts, full_evidence

DATA_FOLDER = Path(__file__).resolve().parent.parent / "data"
ASSESSMENTS_FILE = DATA_FOLDER / "assessments.json"
SCENARIO_FILE = DATA_FOLDER / "planning_scenario.json"

# Default planning scenario. These are our assumptions, and the planner
# can change them. The small scenario has more flagged accounts than the
# analysts have hours for, so the accounts compete for the same hours.
SCENARIO_TOP_N = 15
SCENARIO_ANALYSTS = 2
SCENARIO_HOURS_PER_ANALYST = 10


def build_assessments():
    accounts = load_accounts()
    assessments = []

    for account in accounts:
        evidence = full_evidence(account)

        result = assess_account(
            evidence,
            account["monthly_bill"],
            account["account_id"]
        )

        assessments.append({
            "account_id": result["account_id"],
            "monthly_bill": round(result["monthly_bill"], 2),
            "evidence": evidence,
            "p_overrun": round(result["p_overrun"], 4),
            "avoidable_cost": round(result["avoidable_cost"], 2),
            "threshold": round(result["threshold"], 4),
            "expected_loss": round(result["expected_loss"], 2),
            "net_benefit": round(result["expected_loss"] - REVIEW_COST, 2),
            "review_hours": REVIEW_HOURS,
            "flag": result["flag"],
        })

    # Highest expected loss first
    assessments.sort(key=lambda item: item["expected_loss"], reverse=True)

    return {
        "review_cost": REVIEW_COST,
        "review_hours": REVIEW_HOURS,
        "overrun_share": OVERRUN_SHARE,
        "accounts": assessments,
    }


def build_scenario(assessments):
    flagged = [
        account for account in assessments["accounts"]
        if account["flag"]
    ]

    top_accounts = flagged[:SCENARIO_TOP_N]

    total_hours = SCENARIO_ANALYSTS * SCENARIO_HOURS_PER_ANALYST
    hours_needed = sum(account["review_hours"] for account in top_accounts)

    return {
        "review_cost": assessments["review_cost"],
        "resources": {
            "analysts": SCENARIO_ANALYSTS,
            "hours_per_analyst": SCENARIO_HOURS_PER_ANALYST,
            "total_hours": total_hours,
        },
        "hours_needed_to_review_all": hours_needed,
        "accounts": top_accounts,
    }


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)

    with path.open("w", encoding="utf-8") as file:
        json.dump(data, file, indent=2)


def main():
    assessments = build_assessments()
    scenario = build_scenario(assessments)

    write_json(ASSESSMENTS_FILE, assessments)
    write_json(SCENARIO_FILE, scenario)

    flagged_count = sum(1 for a in assessments["accounts"] if a["flag"])

    print(f"Wrote {len(assessments['accounts'])} accounts "
          f"({flagged_count} flagged) to {ASSESSMENTS_FILE}")
    print(f"Wrote {len(scenario['accounts'])} accounts to {SCENARIO_FILE}")
    print(f"Scenario: {scenario['resources']['total_hours']} analyst hours "
          f"available, {scenario['hours_needed_to_review_all']} needed "
          f"to review them all")


if __name__ == "__main__":
    main()