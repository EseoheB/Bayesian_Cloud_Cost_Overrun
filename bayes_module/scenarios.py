# bayes_module/scenarios.py

from bayes_module.inference import query
from bayes_module.decision import decide

ALERT_STATES = ["Fired", "Not_Fired"]
FORECAST_STATES = ["High", "Normal"]
BILLS = [2000, 5000, 10000, 20000, 50000]



def print_decision_table():
    # Print the header
    header = f"{'Alert':<12}{'Forecast':<12}{'P(Overrun)':<14}"

    for bill in BILLS:
        label = "C$" + format(bill, ",")
        header += f"{label:<13}"

    print(header)
    print("-" * len(header))

    # Loop through all alert and forecast combinations
    for alert in ALERT_STATES:
        for forecast in FORECAST_STATES:

            evidence = {
                "CostAnomalyAlert": alert,
                "ForecastVariance": forecast
            }

            # Get probability of overrun
            p = query("MonthlyCostOverrun", evidence)["Yes"]

            # Build the output row
            row = f"{alert:<12}{forecast:<12}{p:<14.4f}"

            # Check each monthly bill
            for bill in BILLS:
                result = decide(p, bill)
                status = "FLAG" if result["flag"] else "-"
                row += f"{status:<13}"

            print(row)


if __name__ == "__main__":
    print_decision_table()
