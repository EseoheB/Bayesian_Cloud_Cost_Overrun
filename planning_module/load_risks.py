"""Read the sample BN output (JSON) into a list of AccountRisk objects."""
import json
from pathlib import Path

from contracts import AccountRisk

MODULE_DIR = Path(__file__).resolve().parent
BN_DATA = MODULE_DIR.parent / "data" / "planner_risks.json"   # real BN output (400 accounts)
SAMPLE_DATA = MODULE_DIR / "sample_risks.json"                # small 6-account sample (tests)


def load_risks(file_path):
    """Open the JSON file and turn each account into an AccountRisk."""
    with open(file_path) as file:
        data = json.load(file)

    risks = []
    for account in data["accounts"]:
        risk = AccountRisk(
            account_id=account["account_id"],
            monthly_bill=account["monthly_bill"],
            p_overrun=account["p_overrun"],
            avoidable_cost=account["avoidable_cost"],
            expected_loss=account["expected_loss"],
            p_causes=account["p_causes"],
            risk_after_fixes=account["risk_after_fixes"],
        )
        risks.append(risk)
    return risks


if __name__ == "__main__":
    for risk in load_risks("sample_risks.json"):
        print(f"{risk.account_id}: bill C${risk.monthly_bill:,.0f}, "
              f"P(overrun) {risk.p_overrun:.3f}, "
              f"expected loss C${risk.expected_loss:,.2f}")
