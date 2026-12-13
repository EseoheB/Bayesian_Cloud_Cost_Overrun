"""Data contract shared between the Bayesian network and the planner."""
from dataclasses import dataclass


@dataclass
class AccountRisk:
    account_id: str           # e.g. "A"
    monthly_bill: float       # C$
    p_overrun: float          # BN: chance the account goes over budget
    avoidable_cost: float     # 10% of the monthly bill (C$)
    expected_loss: float      # p_overrun x avoidable_cost (C$)
    p_causes: dict            # BN: {"idle": 0.44, "autoscaling": 0.33, "genai": 1.0}
    risk_after_fixes: dict    # BN what-if: {"none": 0.945, "idle": 0.8755, ...}
