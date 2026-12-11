# bayes_module/whatif.py

import itertools

from bayes_module.inference import CPTS, NODE_STATES, probability_of_story, query


ROOTS = [
    "TrafficSpike",
    "AutoscalingMisconfigured",
    "IdleOrphanedResources",
    "CommitmentCoverage",
    "GenAIWorkloadRunning",
]

FIXABLE = {
    "idle": "IdleOrphanedResources",
    "autoscaling": "AutoscalingMisconfigured",
    "genai": "GenAIWorkloadRunning",
}


def fix_combinations():
    combinations = []

    for size in range(4):
        combinations.extend(
            itertools.combinations(list(FIXABLE), size)
        )

    return combinations


def fix_key(chosen):
    if not chosen:
        return "none"

    return "+".join(chosen)


def overrun_given_roots(roots, cpts=None):
    if cpts is None:
        cpts = CPTS

    traffic, autoscaling, idle, commitment, genai = roots

    p_excess_yes = cpts["ExcessComputeUsage"][
        (traffic, autoscaling)
    ]

    p_spend_yes = cpts["SpendInefficiency"][
        (idle, commitment)
    ]

    total = 0.0

    for excess, p_excess in [
        ("Yes", p_excess_yes),
        ("No", 1 - p_excess_yes),
    ]:
        for spend, p_spend in [
            ("Yes", p_spend_yes),
            ("No", 1 - p_spend_yes),
        ]:
            p_overrun = cpts["MonthlyCostOverrun"][
                (excess, spend, genai)
            ]

            total += p_excess * p_spend * p_overrun

    return total


def root_posterior(evidence, cpts=None):
    if cpts is None:
        cpts = CPTS

    totals = {}

    for combo in itertools.product(
        *[NODE_STATES[node] for node in NODE_STATES]
    ):
        story = dict(zip(NODE_STATES, combo))

        if any(
            story[node] != value
            for node, value in evidence.items()
        ):
            continue

        roots = tuple(story[node] for node in ROOTS)
        totals[roots] = (
            totals.get(roots, 0.0)
            + probability_of_story(story, cpts)
        )

    grand_total = sum(totals.values())

    if grand_total == 0:
        raise ValueError("Evidence has zero probability.")

    return {
        roots: probability / grand_total
        for roots, probability in totals.items()
    }


def predicted_risk(posterior, fixed_nodes, cpts=None):
    if cpts is None:
        cpts = CPTS

    total = 0.0

    for roots, weight in posterior.items():
        modified_roots = list(roots)

        for node in fixed_nodes:
            position = ROOTS.index(node)
            modified_roots[position] = "No"

        risk = overrun_given_roots(
            tuple(modified_roots),
            cpts
        )

        total += weight * risk

    return total


def what_if(evidence, cpts=None):
    if cpts is None:
        cpts = CPTS

    posterior = root_posterior(evidence, cpts)
    current_risk = query("MonthlyCostOverrun", evidence, cpts)["Yes"]
    baseline = predicted_risk(posterior, [], cpts)

    p_causes = {}

    for name, node in FIXABLE.items():
        p_causes[name] = sum(
            weight
            for roots, weight in posterior.items()
            if roots[ROOTS.index(node)] == "Yes"
        )

    risk_after_fixes = {}

    for chosen in fix_combinations():
        fixed_nodes = [
            FIXABLE[name] for name in chosen
        ]

        key = fix_key(chosen)

        after = predicted_risk(
            posterior,
            fixed_nodes,
            cpts
        )

        risk_after_fixes[key] = current_risk * after / baseline

    return {
        "p_causes": p_causes,
        "risk_after_fixes": risk_after_fixes,
    }


if __name__ == "__main__":
    evidence = {
        "CostAnomalyAlert": "Fired",
        "ForecastVariance": "High",
        "GenAIWorkloadRunning": "Yes",
    }
    result = what_if(evidence)
    print("Causes:", {k: round(v, 4) for k, v in result["p_causes"].items()})
    print("Risk after fixes:", {k: round(v, 4) for k, v in result["risk_after_fixes"].items()})