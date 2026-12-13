
import copy

from bayes_module.inference import query, CPTS
from bayes_module.decision import decide, REVIEW_COST, OVERRUN_SHARE
from bayes_module.scenarios import ALERT_STATES, FORECAST_STATES, BILLS


def evaluate(cpts):
    """
    For each alert and forecast combination, return a list of dictionaries
    with: p, flags (one True/False per bill in BILLS) and switch_bill.
    """
    results = []

    for alert in ALERT_STATES:
        for forecast in FORECAST_STATES:
            evidence = {
                "CostAnomalyAlert": alert,
                "ForecastVariance": forecast
            }

            p = query("MonthlyCostOverrun", evidence, cpts)["Yes"]

            flags = [
                decide(p, bill)["flag"]
                for bill in BILLS
            ]

            switch_bill = REVIEW_COST / (OVERRUN_SHARE * p)

            results.append({
                "alert": alert,
                "forecast": forecast,
                "p": p,
                "flags": flags,
                "switch_bill": switch_bill
            })

    return results


def make_variations():
    """
    Return a list of (label, cpts_copy) pairs.
    Each copy changes ONE thing from the base tables.
    """
    variations = []

    for change in [-0.10, -0.05, 0.05, 0.10]:
        cpts = copy.deepcopy(CPTS)

        for key in cpts["MonthlyCostOverrun"]:
            cpts["MonthlyCostOverrun"][key] = min(
                0.99,
                max(0.01, cpts["MonthlyCostOverrun"][key] + change)
            )

        variations.append((f"Overrun {change:+.2f}", cpts))

    for value in [0.20, 0.40]:
        cpts = copy.deepcopy(CPTS)
        cpts["TrafficSpike"][()] = value
        variations.append((f"TrafficSpike {value:.2f}", cpts))

    for value in [0.20, 0.30, 0.50]:
        cpts = copy.deepcopy(CPTS)
        cpts["IdleOrphanedResources"][()] = value
        variations.append((f"Idle prior {value:.2f}", cpts))

    return variations


def print_sensitivity():
    base_results = evaluate(CPTS)

    print(
        f"{'Variation':<22}"
        f"{'P(Overrun) values':<34}"
        f"{'Quiet switch bill':<20}"
        f"{'Flags changed':<15}"
    )

    print("-" * 91)

    for label, cpts in make_variations():
        changed_results = evaluate(cpts)

        flags_changed = 0

        for base, changed in zip(base_results, changed_results):
            for base_flag, changed_flag in zip(
                base["flags"], changed["flags"]
            ):
                if base_flag != changed_flag:
                    flags_changed += 1

        probabilities = ", ".join(
            f"{result['p']:.4f}"
            for result in changed_results
        )

        quiet_result = next(
            result for result in changed_results
            if result["alert"] == "Not_Fired"
            and result["forecast"] == "Normal"
        )

        switch_text = f"C${quiet_result['switch_bill']:,.0f}"

        print(
            f"{label:<22}"
            f"{probabilities:<34}"
            f"{switch_text:<20}"
            f"{flags_changed:<15}"
        )


if __name__ == "__main__":
    print_sensitivity()
