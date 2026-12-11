"""
Bayesian Network for monthly cloud cost overrun risk.

This script builds a 10-node discrete Bayesian Network that helps a FinOps
analyst decide whether to flag a cloud account for a cost review before the
month closes. It:

1. Defines the network structure (10 nodes, 10 edges).
2. Defines the conditional probability table (CPT) for every node.
3. Checks that the model is valid.
4. Runs five inference queries using Variable Elimination.
5. Applies a cost-based decision rule, with a sensitivity check.
6. Saves a diagram of the network as a PNG file.

Run it from the command line with:
    python cloud_cost_overrun.py

Tested with Python 3.13 and pgmpy 1.1.2.
"""

import warnings

import matplotlib.pyplot as plt
from matplotlib.patches import Patch

# pgmpy shows a harmless deprecation warning while it loads (we don't use
# StructureScore), so the warning is switched off only during these imports
with warnings.catch_warnings():
    warnings.simplefilter("ignore", category=FutureWarning)
    from pgmpy.factors.discrete import TabularCPD
    from pgmpy.inference import VariableElimination
    from pgmpy.models import DiscreteBayesianNetwork


# ---------------------------------------------------------------------------
# Decision rule settings (Canadian dollars)
# ---------------------------------------------------------------------------
REVIEW_HOURS = 2                # midpoint of the 1-3 hours reported by CloudZero (2024)
HOURLY_WAGE = 62.50             # BC median wage, NOC 21231 (Job Bank, 2025)
MISSED_OVERRUN_COST = 1000      # base case: avoidable spend if no review happens
SENSITIVITY_COSTS = [500, 1000, 2000]


def build_network_structure():
    """
    Create the network structure with no probabilities yet.

    Returns:
        DiscreteBayesianNetwork: the empty network with all 10 edges.
    """
    # Each pair is one arrow in the network: (parent, child)
    network_edges = [
        ("TrafficSpike", "ExcessComputeUsage"),
        ("AutoscalingMisconfigured", "ExcessComputeUsage"),
        ("IdleOrphanedResources", "SpendInefficiency"),
        ("CommitmentCoverage", "SpendInefficiency"),
        ("ExcessComputeUsage", "MonthlyCostOverrun"),
        ("SpendInefficiency", "MonthlyCostOverrun"),
        ("GenAIWorkloadRunning", "MonthlyCostOverrun"),
        ("GenAIWorkloadRunning", "ForecastVariance"),
        ("MonthlyCostOverrun", "CostAnomalyAlert"),
        ("MonthlyCostOverrun", "ForecastVariance"),
    ]
    return DiscreteBayesianNetwork(network_edges)


def build_root_cpds():
    """
    Create the CPDs for the five root nodes (nodes with no parents).

    The risk state is always listed first, so the first row of values is
    always the probability of the risk state.

    Returns:
        list: five TabularCPD objects.
    """
    cpd_traffic_spike = TabularCPD(
        variable="TrafficSpike",
        variable_card=2,               # 2 states: Yes and No
        values=[[0.30],                # P(Yes)
                [0.70]],               # P(No)
        state_names={"TrafficSpike": ["Yes", "No"]},
    )

    cpd_autoscaling = TabularCPD(
        variable="AutoscalingMisconfigured",
        variable_card=2,               # 2 states: Yes and No
        values=[[0.25],                # P(Yes)
                [0.75]],               # P(No)
        state_names={"AutoscalingMisconfigured": ["Yes", "No"]},
    )

    cpd_idle_resources = TabularCPD(
        variable="IdleOrphanedResources",
        variable_card=2,               # 2 states: Yes and No
        values=[[0.40],                # P(Yes)
                [0.60]],               # P(No)
        state_names={"IdleOrphanedResources": ["Yes", "No"]},
    )

    # Low is the risk state, so it comes first
    cpd_commitment = TabularCPD(
        variable="CommitmentCoverage",
        variable_card=2,               # 2 states: Low and High
        values=[[0.55],                # P(Low)
                [0.45]],               # P(High)
        state_names={"CommitmentCoverage": ["Low", "High"]},
    )

    cpd_genai = TabularCPD(
        variable="GenAIWorkloadRunning",
        variable_card=2,               # 2 states: Yes and No
        values=[[0.58],                # P(Yes)
                [0.42]],               # P(No)
        state_names={"GenAIWorkloadRunning": ["Yes", "No"]},
    )

    return [cpd_traffic_spike, cpd_autoscaling, cpd_idle_resources,
            cpd_commitment, cpd_genai]


def build_child_cpds():
    """
    Create the CPDs for the five nodes that have parents.

    In each table, the columns follow the parents' states in the order the
    parents are listed, with the last parent changing fastest.

    Returns:
        list: five TabularCPD objects.
    """
    # Column order: (Spike=Yes, Auto=Yes), (Yes, No), (No, Yes), (No, No)
    cpd_excess_compute = TabularCPD(
        variable="ExcessComputeUsage",
        variable_card=2,
        values=[[0.95, 0.40, 0.75, 0.10],   # P(Excess = Yes) for each column
                [0.05, 0.60, 0.25, 0.90]],  # P(Excess = No) for each column
        evidence=["TrafficSpike", "AutoscalingMisconfigured"],
        evidence_card=[2, 2],               # each parent has 2 states
        state_names={
            "ExcessComputeUsage": ["Yes", "No"],
            "TrafficSpike": ["Yes", "No"],
            "AutoscalingMisconfigured": ["Yes", "No"],
        },
    )

    # Column order: (Idle=Yes, Coverage=Low), (Yes, High), (No, Low), (No, High)
    cpd_spend_inefficiency = TabularCPD(
        variable="SpendInefficiency",
        variable_card=2,
        values=[[0.95, 0.85, 0.70, 0.10],   # P(Inefficiency = Yes) for each column
                [0.05, 0.15, 0.30, 0.90]],  # P(Inefficiency = No) for each column
        evidence=["IdleOrphanedResources", "CommitmentCoverage"],
        evidence_card=[2, 2],
        state_names={
            "SpendInefficiency": ["Yes", "No"],
            "IdleOrphanedResources": ["Yes", "No"],
            "CommitmentCoverage": ["Low", "High"],
        },
    )

    # Column order (Excess, Inefficiency, GenAI):
    # (Y,Y,Y), (Y,Y,N), (Y,N,Y), (Y,N,N), (N,Y,Y), (N,Y,N), (N,N,Y), (N,N,N)
    cpd_monthly_overrun = TabularCPD(
        variable="MonthlyCostOverrun",
        variable_card=2,
        values=[[0.90, 0.80, 0.75, 0.60, 0.50, 0.30, 0.25, 0.05],   # P(Overrun = Yes)
                [0.10, 0.20, 0.25, 0.40, 0.50, 0.70, 0.75, 0.95]],  # P(Overrun = No)
        evidence=["ExcessComputeUsage", "SpendInefficiency", "GenAIWorkloadRunning"],
        evidence_card=[2, 2, 2],
        state_names={
            "MonthlyCostOverrun": ["Yes", "No"],
            "ExcessComputeUsage": ["Yes", "No"],
            "SpendInefficiency": ["Yes", "No"],
            "GenAIWorkloadRunning": ["Yes", "No"],
        },
    )

    # Column order: (Overrun=Yes), (Overrun=No)
    cpd_cost_anomaly = TabularCPD(
        variable="CostAnomalyAlert",
        variable_card=2,
        values=[[0.80, 0.15],               # P(Alert = Fired) for each column
                [0.20, 0.85]],              # P(Alert = Not_Fired) for each column
        evidence=["MonthlyCostOverrun"],
        evidence_card=[2],
        state_names={
            "CostAnomalyAlert": ["Fired", "Not_Fired"],
            "MonthlyCostOverrun": ["Yes", "No"],
        },
    )

    # Forecast Variance means an UPWARD revision of the month-end forecast of
    # more than 10% since the start of the month. A downward revision counts
    # as Normal, because it is not evidence of an overrun.
    #
    # Sensor model simplification: Cost Anomaly Alert and Forecast Variance are
    # both treated as sensors that respond to Monthly Cost Overrun (the forecast
    # also responds to GenAI). Given the overrun outcome, the alert and the
    # forecast are independent, so neither one adds information about the cause.
    # Column order: (Overrun=Yes, GenAI=Yes), (Yes, No), (No, Yes), (No, No)
    cpd_forecast_variance = TabularCPD(
        variable="ForecastVariance",
        variable_card=2,
        values=[[0.84, 0.75, 0.30, 0.04],   # P(Forecast goes up > 10%) for each column
                [0.16, 0.25, 0.70, 0.96]],  # P(Forecast normal or down) for each column
        evidence=["MonthlyCostOverrun", "GenAIWorkloadRunning"],
        evidence_card=[2, 2],
        state_names={
            "ForecastVariance": ["High", "Normal"],
            "MonthlyCostOverrun": ["Yes", "No"],
            "GenAIWorkloadRunning": ["Yes", "No"],
        },
    )

    return [cpd_excess_compute, cpd_spend_inefficiency, cpd_monthly_overrun,
            cpd_cost_anomaly, cpd_forecast_variance]


def build_model():
    """
    Build the full network: structure plus all 10 CPDs.

    Returns:
        DiscreteBayesianNetwork: the complete, validated model.
    """
    cost_model = build_network_structure()
    cost_model.add_cpds(*build_root_cpds(), *build_child_cpds())

    # check_model() confirms every CPD matches the structure and every column sums to 1
    print("Model valid:", cost_model.check_model())
    return cost_model


def run_queries(inference_engine):
    """
    Run the prior check and the five inference queries, and print each result.

    Args:
        inference_engine (VariableElimination): the inference engine for the model.

    Returns:
        dict: every query result, keyed by a short name.
    """
    query_results = {}

    # Prior: P(Overrun) with no evidence
    query_results["prior"] = inference_engine.query(variables=["MonthlyCostOverrun"])

    # Query 1 (single evidence): the cost anomaly alert has fired
    query_results["query_1"] = inference_engine.query(
        variables=["MonthlyCostOverrun"],
        evidence={"CostAnomalyAlert": "Fired"},
    )

    # Query 2 (multiple evidence): the alert has fired and forecast variance is high
    query_results["query_2"] = inference_engine.query(
        variables=["MonthlyCostOverrun"],
        evidence={"CostAnomalyAlert": "Fired", "ForecastVariance": "High"},
    )

    # Query 3 (absence of evidence): no alert and a normal forecast
    query_results["query_3"] = inference_engine.query(
        variables=["MonthlyCostOverrun"],
        evidence={"CostAnomalyAlert": "Not_Fired", "ForecastVariance": "Normal"},
    )

    # Query 4a (diagnostic reasoning, part 1 of explaining away): excess usage only
    query_results["query_4a"] = inference_engine.query(
        variables=["AutoscalingMisconfigured"],
        evidence={"ExcessComputeUsage": "Yes"},
    )

    # Query 4b (explaining away): excess usage and a traffic spike
    query_results["query_4b"] = inference_engine.query(
        variables=["AutoscalingMisconfigured"],
        evidence={"ExcessComputeUsage": "Yes", "TrafficSpike": "Yes"},
    )

    # Query 5 (explaining away with GenAI): alert, high variance and a GenAI workload
    query_results["query_5"] = inference_engine.query(
        variables=["MonthlyCostOverrun"],
        evidence={
            "CostAnomalyAlert": "Fired",
            "ForecastVariance": "High",
            "GenAIWorkloadRunning": "Yes",
        },
    )

    query_titles = {
        "prior": "Prior: no evidence",
        "query_1": "Query 1: single evidence (alert fired)",
        "query_2": "Query 2: multiple evidence (alert fired, forecast high)",
        "query_3": "Query 3: absence of evidence (no alert, forecast normal)",
        "query_4a": "Query 4a: diagnostic reasoning (excess usage)",
        "query_4b": "Query 4b: explaining away (excess usage, traffic spike)",
        "query_5": "Query 5: explaining away with GenAI (alert, forecast high, GenAI)",
    }
    for query_name, title in query_titles.items():
        print()
        print(title)
        print(query_results[query_name])

    return query_results


def apply_decision_rule(query_results):
    """
    Decide whether to flag each situation for review, then run a sensitivity check.

    The rule flags an account when P(Overrun) is greater than the cost of a
    review divided by the avoidable cost of a missed overrun.

    Args:
        query_results (dict): the results returned by run_queries().
    """
    review_cost = REVIEW_HOURS * HOURLY_WAGE        # 2 x 62.50 = 125
    flag_threshold = review_cost / MISSED_OVERRUN_COST

    print()
    print(f"Cost of a review: C${review_cost:,.2f}")
    print(f"Avoidable cost of a missed overrun: C${MISSED_OVERRUN_COST:,.2f}")
    print(f"Flag threshold: {flag_threshold:.4f}")
    print()

    # Collect P(Overrun = Yes) from each query that is about the overrun
    overrun_results = {
        "Prior (no evidence)":
            query_results["prior"].get_value(MonthlyCostOverrun="Yes"),
        "Query 1: Alert fired":
            query_results["query_1"].get_value(MonthlyCostOverrun="Yes"),
        "Query 2: Alert + Forecast High":
            query_results["query_2"].get_value(MonthlyCostOverrun="Yes"),
        "Query 3: No warning signs":
            query_results["query_3"].get_value(MonthlyCostOverrun="Yes"),
        "Query 5: Alert + Forecast + GenAI":
            query_results["query_5"].get_value(MonthlyCostOverrun="Yes"),
    }

    # Apply the rule to each situation
    print("Decisions at the base-case threshold:")
    for situation, probability in overrun_results.items():
        if probability > flag_threshold:
            decision = "FLAG for review"
        else:
            decision = "No review needed"
        print(f"  {situation:<36} P(Overrun) = {probability:.4f}  ->  {decision}")
    print()

    # Sensitivity check: try a lower and a higher missed-overrun cost
    print("Sensitivity check:")
    for test_cost in SENSITIVITY_COSTS:
        test_threshold = review_cost / test_cost
        flagged = []
        for situation, probability in overrun_results.items():
            if probability > test_threshold:
                flagged.append(situation.split(":")[0])
        print(f"  Missed cost C${test_cost:>5}: threshold = {test_threshold:.4f}, "
              f"flagged = {flagged}")
    print()

    # How expensive would a missed overrun need to be before Query 3 is flagged?
    break_even_cost = review_cost / overrun_results["Query 3: No warning signs"]
    print(f"Query 3 would only be flagged if a missed overrun cost more than "
          f"C${break_even_cost:,.0f}")


def draw_network(cost_model, file_name="cost_overrun_network.png"):
    """
    Draw the network and save it as a PNG image.

    The arrows are read from the model itself, so the diagram always matches
    the code. No title is drawn, because the APA figure title goes in the report.

    Args:
        cost_model (DiscreteBayesianNetwork): the model to draw.
        file_name (str): where to save the image.
    """
    # Where each node sits on the page: (x, y). Causes at the top, evidence at the bottom.
    node_positions = {
        "TrafficSpike": (0.0, 4.0),
        "AutoscalingMisconfigured": (2.4, 4.0),
        "IdleOrphanedResources": (5.0, 4.0),
        "CommitmentCoverage": (7.4, 4.0),
        "ExcessComputeUsage": (1.2, 2.8),
        "SpendInefficiency": (6.2, 2.8),
        "GenAIWorkloadRunning": (9.6, 2.8),
        "MonthlyCostOverrun": (3.7, 1.6),
        "CostAnomalyAlert": (2.2, 0.3),
        "ForecastVariance": (6.4, 0.3),
    }

    # The label shown in each box: readable name plus its states
    node_labels = {
        "TrafficSpike": "Traffic\nSpike\n(Yes / No)",
        "AutoscalingMisconfigured": "Autoscaling\nMisconfigured\n(Yes / No)",
        "IdleOrphanedResources": "Idle or Orphaned\nResources\n(Yes / No)",
        "CommitmentCoverage": "Commitment\nCoverage\n(Low / High)",
        "ExcessComputeUsage": "Excess Compute\nUsage\n(Yes / No)",
        "SpendInefficiency": "Spend\nInefficiency\n(Yes / No)",
        "GenAIWorkloadRunning": "GenAI Workload\nRunning\n(Yes / No)",
        "MonthlyCostOverrun": "Monthly Cost\nOverrun\n(Yes / No)",
        "CostAnomalyAlert": "Cost Anomaly\nAlert\n(Fired / Not Fired)",
        "ForecastVariance": "Forecast\nVariance\n(Up >10% / Normal)",
    }

    # Each node's role in the network decides its colour
    root_colour = "#cfe2f3"          # light blue: root causes
    middle_colour = "#d9ead3"        # light green: intermediate nodes
    central_colour = "#fce5cd"       # light orange: the query node
    evidence_colour = "#e6d7f0"      # light purple: evidence the analyst observes

    node_colours = {
        "TrafficSpike": root_colour,
        "AutoscalingMisconfigured": root_colour,
        "IdleOrphanedResources": root_colour,
        "CommitmentCoverage": root_colour,
        "GenAIWorkloadRunning": root_colour,
        "ExcessComputeUsage": middle_colour,
        "SpendInefficiency": middle_colour,
        "MonthlyCostOverrun": central_colour,
        "CostAnomalyAlert": evidence_colour,
        "ForecastVariance": evidence_colour,
    }

    figure, axes = plt.subplots(figsize=(13, 7.5))

    # Draw every node as a rounded box with the same shape
    node_boxes = {}
    for node_name, (x, y) in node_positions.items():
        node_boxes[node_name] = axes.text(
            x, y, node_labels[node_name],
            ha="center", va="center", fontsize=10,
            bbox=dict(boxstyle="round,pad=0.5", facecolor=node_colours[node_name],
                      edgecolor="#333333", linewidth=1.2),
            zorder=3,
        )

    # Draw one arrow for every edge, from the parent box to the child box
    for parent, child in cost_model.edges():
        axes.annotate(
            "",
            xy=node_positions[child], xytext=node_positions[parent],
            arrowprops=dict(arrowstyle="-|>", color="#333333", linewidth=1.3,
                            mutation_scale=18,
                            patchA=node_boxes[parent].get_bbox_patch(),
                            patchB=node_boxes[child].get_bbox_patch()),
            zorder=4,
        )

    # Add a legend explaining the colours
    legend_items = [
        Patch(facecolor=root_colour, edgecolor="#333333", label="Root cause"),
        Patch(facecolor=middle_colour, edgecolor="#333333", label="Intermediate node"),
        Patch(facecolor=central_colour, edgecolor="#333333", label="Query node"),
        Patch(facecolor=evidence_colour, edgecolor="#333333", label="Evidence node"),
    ]
    axes.legend(handles=legend_items, loc="lower right", fontsize=10, frameon=True)

    axes.set_xlim(-1.2, 10.8)
    axes.set_ylim(-0.6, 4.8)
    axes.axis("off")

    figure.savefig(file_name, dpi=300, bbox_inches="tight")
    plt.close(figure)
    print()
    print(f"Network diagram saved as {file_name}")


def main():
    """Build the model, run every query, apply the decision rule and save the diagram."""
    cost_model = build_model()
    inference_engine = VariableElimination(cost_model)
    query_results = run_queries(inference_engine)
    apply_decision_rule(query_results)
    draw_network(cost_model)


if __name__ == "__main__":
    main()
