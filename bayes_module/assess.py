
from bayes_module.inference import query, NODE_STATES
from bayes_module.decision import decide


def assess_account(evidence, monthly_bill, account_id=None):
    """
    Estimate the overrun risk for one account and decide whether to flag it.

    Args:
        evidence (dict): observed nodes, e.g. {"CostAnomalyAlert": "Fired"}.
        monthly_bill (float): the account's monthly bill in C$.
        account_id (str): optional label, returned unchanged.

    Returns:
        dict with: account_id, p_overrun, monthly_bill, avoidable_cost,
        threshold, expected_loss, flag.
    """

    # 1. Validate evidence
    for node, state in evidence.items():
        if node not in NODE_STATES:
            raise ValueError(f"Unknown evidence node: {node}")

        if node == "MonthlyCostOverrun":
            raise ValueError(
                "MonthlyCostOverrun is the target, not evidence."
            )

        if state not in NODE_STATES[node]:
            raise ValueError(
                f"Invalid state '{state}' for node '{node}'."
            )

    # 2. Calculate probability of overrun
    p_overrun = query("MonthlyCostOverrun", evidence)["Yes"]

    # 3. Make the decision
    decision = decide(p_overrun, monthly_bill)

    # 4. Return the assessment
    return {
        "account_id": account_id,
        "p_overrun": p_overrun,
        "monthly_bill": monthly_bill,
        "avoidable_cost": decision["avoidable_cost"],
        "threshold": decision["threshold"],
        "expected_loss": decision["expected_loss"],
        "flag": decision["flag"]
    }


if __name__ == "__main__":
    print(assess_account(
        {"CostAnomalyAlert": "Fired", "ForecastVariance": "High"},
        10000,
        "A1"
    ))

    print(assess_account({}, 10000, "A2"))

    print(assess_account(
        {"CostAnomalyAlert": "Not_Fired", "ForecastVariance": "Normal"},
        20000,
        "A3"
    ))
