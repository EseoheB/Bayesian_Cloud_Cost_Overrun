
REVIEW_HOURS = 2
HOURLY_WAGE = 62.50
REVIEW_COST = REVIEW_HOURS * HOURLY_WAGE
OVERRUN_SHARE = 0.10


def decide(p_overrun, monthly_bill, share=OVERRUN_SHARE, review_cost=REVIEW_COST):
    """
    Decide whether to flag an account for review.

    Returns a dictionary with: p_overrun, monthly_bill, avoidable_cost,
    threshold, expected_loss and flag (True or False).
    """

    if monthly_bill <= 0:
        raise ValueError("Monthly bill must be greater than zero.")

    if share <= 0:
        raise ValueError("Share must be greater than zero.")

    if not 0 <= p_overrun <= 1:
        raise ValueError("p_overrun must be between 0 and 1.")

    avoidable_cost = share * monthly_bill
    threshold = review_cost / avoidable_cost
    expected_loss = p_overrun * avoidable_cost
    flag = expected_loss > review_cost

    return {
        "p_overrun": p_overrun,
        "monthly_bill": monthly_bill,
        "avoidable_cost": avoidable_cost,
        "threshold": threshold,
        "expected_loss": expected_loss,
        "flag": flag,
    }

if __name__ == "__main__":
    for p, bill in [(0.4838, 10000), (0.0480, 10000), (0.0480, 20000), (0.0480, 50000)]:
        result = decide(p, bill)
        print(bill, result["threshold"], result["expected_loss"], result["flag"])