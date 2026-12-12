import json
from pathlib import Path

from bayes_module.assess import assess_account
from bayes_module.decision import REVIEW_COST, REVIEW_HOURS, OVERRUN_SHARE
from bayes_module.evaluate import load_accounts, full_evidence, observable_evidence
from bayes_module.data_gen import EFFECT_AUTOSCALING, EFFECT_GENAI, EFFECT_IDLE
from bayes_module.whatif import what_if, fix_combinations, fix_key
from knowledge_base import CloudKnowledgeBase

DATA_FOLDER = Path(__file__).resolve().parent.parent / "data"
ASSESSMENTS_FILE = DATA_FOLDER / "assessments.json"
PLANNER_FILE = DATA_FOLDER / "planner_risks.json"
TRUTH_FILE = DATA_FOLDER / "ground_truth.json"

PLANNER_SOURCE = (
    "Synthetic accounts (seed 42). The Knowledge Base turns each account's "
    "raw data into evidence, and the Bayesian network scores it. Where the "
    "Knowledge Base had too little data to answer a question, that node is "
    "left out and the network estimates it."
)

# Share of the bill that fixing each cause removes from the overspend.
FIX_EFFECT = {
    "idle": EFFECT_IDLE,
    "autoscaling": EFFECT_AUTOSCALING,
    "genai": EFFECT_GENAI,
}

TRUTH_NOTE = (
    "For scoring only. The planner must not read this file when "
    "choosing a plan. Join to planner_risks.json by account_id. "
    "overspend_pct is the true overspend as a share of the monthly bill "
    "(an overrun is more than 0.10, negative means below plan). "
    "overspend_amount is overspend_pct times the monthly bill, in C$. "
    "true_saving is what fixing each cause really removes from the bill in "
    "C$ (0 if the cause is not present), and savings add up across fixes. "
    "overrun_after_fixes says whether the account would still overrun "
    "(overspend above 0.10) after each combination of fixes."
)


def is_yes(value):
    return str(value).strip().lower() in ("yes", "true", "1")


def true_causes(account):
    """The causes that really exist in the synthetic account."""
    states = full_evidence(account)
    return {
        "idle": states["IdleOrphanedResources"] == "Yes",
        "autoscaling": states["AutoscalingMisconfigured"] == "Yes",
        "genai": states["GenAIWorkloadRunning"] == "Yes",
        "traffic_spike": states["TrafficSpike"] == "Yes",
        "low_commitment": states["CommitmentCoverage"] == "Low",
    }


def true_savings(account, causes):
    """Real C$ saving of fixing each cause (0 if the cause is not there)."""
    return {
        name: round(FIX_EFFECT[name] * account["monthly_bill"], 2)
        if causes[name] else 0.0
        for name in FIX_EFFECT
    }


def overrun_after_fixes(account, causes):
    """Would the account still overrun after each combination of fixes?"""
    overspend = float(account["overspend_pct"])
    result = {}

    for chosen in fix_combinations():
        removed = sum(FIX_EFFECT[name] for name in chosen if causes[name])
        result[fix_key(chosen)] = bool(overspend - removed > 0.10)

    return result


def round_all(values, digits=4):
    return {key: round(float(value), digits) for key, value in values.items()}


def build_rows(use_kb=True):
    """
    One row per account. By default the evidence comes from the Knowledge
    Base (the real pipeline). With use_kb=False it comes straight from the
    CSV with the hidden causes removed (used to compare the two).
    """
    kb = CloudKnowledgeBase.from_file() if use_kb else None
    rows = []

    for account in load_accounts():
        if use_kb:
            evidence = kb.evidence(account["account_id"])
        else:
            evidence = observable_evidence(account)

        result = assess_account(
            evidence,
            account["monthly_bill"],
            account["account_id"]
        )
        extra = what_if(evidence)

        # The "no fixes" risk must equal the account's current risk.
        if abs(extra["risk_after_fixes"]["none"] - result["p_overrun"]) > 1e-9:
            raise ValueError(
                f"Risk mismatch for account {account['account_id']}"
            )

        rows.append({
            "account": account,
            "evidence": evidence,
            "result": result,
            "extra": extra,
        })

    # Highest expected loss first
    rows.sort(key=lambda row: row["result"]["expected_loss"], reverse=True)
    return rows


def build_planner_file(rows):
    accounts = []

    for row in rows:
        result = row["result"]
        accounts.append({
            "account_id": result["account_id"],
            "monthly_bill": round(result["monthly_bill"], 2),
            "evidence": row["evidence"],
            "p_overrun": round(result["p_overrun"], 4),
            "avoidable_cost": round(result["avoidable_cost"], 2),
            "expected_loss": round(result["expected_loss"], 2),
            "p_causes": round_all(row["extra"]["p_causes"]),
            "risk_after_fixes": round_all(row["extra"]["risk_after_fixes"]),
        })

    return {"source": PLANNER_SOURCE, "accounts": accounts}


def build_assessments_file(rows):
    accounts = []

    for row in rows:
        result = row["result"]
        accounts.append({
            "account_id": result["account_id"],
            "monthly_bill": round(result["monthly_bill"], 2),
            "evidence": row["evidence"],
            "p_overrun": round(result["p_overrun"], 4),
            "avoidable_cost": round(result["avoidable_cost"], 2),
            "threshold": round(result["threshold"], 4),
            "expected_loss": round(result["expected_loss"], 2),
            "net_benefit": round(result["expected_loss"] - REVIEW_COST, 2),
            "review_hours": REVIEW_HOURS,
            "flag": result["flag"],
        })

    return {
        "review_cost": REVIEW_COST,
        "review_hours": REVIEW_HOURS,
        "overrun_share": OVERRUN_SHARE,
        "accounts": accounts,
    }


def build_truth_file(rows):
    accounts = []

    for row in rows:
        account = row["account"]
        overspend_pct = float(account["overspend_pct"])
        causes = true_causes(account)
        accounts.append({
            "account_id": account["account_id"],
            "monthly_bill": round(account["monthly_bill"], 2),
            "true_causes": causes,
            "actual_overrun": is_yes(account["actual_overrun"]),
            "overspend_pct": round(overspend_pct, 6),
            "overspend_amount": round(overspend_pct * account["monthly_bill"], 2),
            "true_saving": true_savings(account, causes),
            "overrun_after_fixes": overrun_after_fixes(account, causes),
        })

    return {"note": TRUTH_NOTE, "accounts": accounts}


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)

    with path.open("w", encoding="utf-8") as file:
        json.dump(data, file, indent=2)


def main():
    rows = build_rows()

    planner = build_planner_file(rows)
    assessments = build_assessments_file(rows)
    truth = build_truth_file(rows)

    write_json(PLANNER_FILE, planner)
    write_json(ASSESSMENTS_FILE, assessments)
    write_json(TRUTH_FILE, truth)

    flagged = sum(1 for account in assessments["accounts"] if account["flag"])
    overruns = sum(1 for account in truth["accounts"] if account["actual_overrun"])

    print(f"Wrote {len(planner['accounts'])} accounts to {PLANNER_FILE}")
    print(f"Wrote {len(assessments['accounts'])} accounts "
          f"({flagged} flagged) to {ASSESSMENTS_FILE}")
    print(f"Wrote {len(truth['accounts'])} accounts "
          f"({overruns} real overruns) to {TRUTH_FILE}")


if __name__ == "__main__":
    main()