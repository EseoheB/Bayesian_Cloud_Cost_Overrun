import csv
import random
from pathlib import Path

OUTPUT = Path(__file__).resolve().parent.parent / "data" / "accounts.csv"

# How much each cause adds to the overspend, as a share of the monthly bill.
# An overrun is an overspend above 0.10.
EFFECT_TRAFFIC = 0.12
EFFECT_AUTOSCALING = 0.10
EFFECT_IDLE = 0.08
EFFECT_LOW_COVERAGE = 0.04
EFFECT_GENAI = 0.10

def generate_accounts(n=400):
    rng = random.Random(42)
    accounts = []

    for i in range(n):
        monthly_bill = round(
            min(100000, max(2000, rng.lognormvariate(9.2, 0.9))),
            2
        )

        traffic = int(rng.random() < 0.25)
        autoscaling = int(rng.random() < 0.20)
        idle = int(rng.random() < 0.35)
        low_coverage = int(rng.random() < 0.50)
        genai = int(rng.random() < 0.45)

        # Hidden actual overspend calculation
        overspend = (
            rng.gauss(-0.06, 0.05)
            + EFFECT_TRAFFIC * traffic
            + EFFECT_AUTOSCALING * autoscaling
            + EFFECT_IDLE * idle
            + EFFECT_LOW_COVERAGE * low_coverage
            + EFFECT_GENAI * genai
        )

        actual_overrun = "Yes" if overspend > 0.10 else "No"

        # Generate alert signal
        run_rate_rise = (
            overspend * rng.uniform(0.8, 1.4)
            + rng.gauss(0, 0.04)
        )
        cost_anomaly_alert = (
            "Fired" if run_rate_rise > 0.10 else "Not_Fired"
        )

        # Generate forecast signal
        forecast_rise = (
            overspend * rng.uniform(0.7, 1.3)
            + rng.gauss(0, 0.04)
        )
        forecast_variance = (
            "High" if forecast_rise > 0.10 else "Normal"
        )

        accounts.append({
            "account_id": f"A{i + 1:03d}",
            "monthly_bill": monthly_bill,
            "traffic_spike": "Yes" if traffic else "No",
            "autoscaling_misconfigured": "Yes" if autoscaling else "No",
            "idle_orphaned_resources": "Yes" if idle else "No",
            "commitment_coverage": "Low" if low_coverage else "High",
            "genai_workload_running": "Yes" if genai else "No",
            "cost_anomaly_alert": cost_anomaly_alert,
            "forecast_variance": forecast_variance,
            "actual_overrun": actual_overrun,
            # Hidden truth, kept for scoring only: overspend as a share
            # of the monthly bill (an overrun is more than 0.10).
            "overspend_pct": round(overspend, 6),
        })

    return accounts


def print_summary(accounts):
    total = len(accounts)

    overrun_rate = sum(
        account["actual_overrun"] == "Yes" for account in accounts
    ) / total

    alert_rate = sum(
        account["cost_anomaly_alert"] == "Fired" for account in accounts
    ) / total

    forecast_rate = sum(
        account["forecast_variance"] == "High" for account in accounts
    ) / total

    print(f"\nGenerated {total} accounts")
    print(f"Overall overrun rate: {overrun_rate:.1%}")
    print(f"Alert fired rate:     {alert_rate:.1%}")
    print(f"Forecast high rate:   {forecast_rate:.1%}")

    print("\nSignal group summary:")
    print(f"{'Group':<16}{'Accounts':<12}{'Share':<12}{'Overrun rate'}")
    print("-" * 52)

    groups = [
        ("Both signals", "Fired", "High"),
        ("Alert only", "Fired", "Normal"),
        ("Forecast only", "Not_Fired", "High"),
        ("Neither", "Not_Fired", "Normal"),
    ]

    for label, alert, forecast in groups:
        group = [
            account for account in accounts
            if account["cost_anomaly_alert"] == alert
            and account["forecast_variance"] == forecast
        ]

        count = len(group)
        share = count / total
        rate = (
            sum(a["actual_overrun"] == "Yes" for a in group) / count
            if count else 0
        )

        print(f"{label:<16}{count:<12}{share:<12.1%}{rate:.1%}")


def main():
    accounts = generate_accounts()

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)

    columns = [
        "account_id",
        "monthly_bill",
        "traffic_spike",
        "autoscaling_misconfigured",
        "idle_orphaned_resources",
        "commitment_coverage",
        "genai_workload_running",
        "cost_anomaly_alert",
        "forecast_variance",
        "actual_overrun",
        "overspend_pct",
    ]

    with OUTPUT.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=columns)
        writer.writeheader()
        writer.writerows(accounts)

    print(f"CSV saved to: {OUTPUT}")
    print_summary(accounts)


if __name__ == "__main__":
    main()