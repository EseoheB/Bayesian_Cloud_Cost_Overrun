# bayes_module/inference.py

import itertools


# --------------------------------------------------
# PART 1: Define node states
# --------------------------------------------------

NODE_STATES = {
    "TrafficSpike": ["Yes", "No"],
    "AutoscalingMisconfigured": ["Yes", "No"],
    "IdleOrphanedResources": ["Yes", "No"],
    "CommitmentCoverage": ["Low", "High"],
    "GenAIWorkloadRunning": ["Yes", "No"],
    "ExcessComputeUsage": ["Yes", "No"],
    "SpendInefficiency": ["Yes", "No"],
    "MonthlyCostOverrun": ["Yes", "No"],
    "CostAnomalyAlert": ["Fired", "Not_Fired"],
    "ForecastVariance": ["High", "Normal"],
}


# --------------------------------------------------
# Define parent relationships
# --------------------------------------------------

PARENTS = {
    "TrafficSpike": (),
    "AutoscalingMisconfigured": (),
    "IdleOrphanedResources": (),
    "CommitmentCoverage": (),
    "GenAIWorkloadRunning": (),

    "ExcessComputeUsage": (
        "TrafficSpike",
        "AutoscalingMisconfigured",
    ),

    "SpendInefficiency": (
        "IdleOrphanedResources",
        "CommitmentCoverage",
    ),

    "MonthlyCostOverrun": (
        "ExcessComputeUsage",
        "SpendInefficiency",
        "GenAIWorkloadRunning",
    ),

    "CostAnomalyAlert": ("MonthlyCostOverrun",),

    "ForecastVariance": (
        "MonthlyCostOverrun",
        "GenAIWorkloadRunning",
    ),
}


# --------------------------------------------------
# PART 1: Store conditional probability tables
# --------------------------------------------------

CPTS = {

    # Root nodes
    "TrafficSpike": {
        (): 0.30
    },

    "AutoscalingMisconfigured": {
        (): 0.25
    },

    "IdleOrphanedResources": {
        (): 0.40
    },

    "CommitmentCoverage": {
        (): 0.55
    },

    "GenAIWorkloadRunning": {
        (): 0.58
    },

    # Intermediate nodes
    "ExcessComputeUsage": {
        ("Yes", "Yes"): 0.95,
        ("Yes", "No"): 0.40,
        ("No", "Yes"): 0.75,
        ("No", "No"): 0.10,
    },

    "SpendInefficiency": {
        ("Yes", "Low"): 0.95,
        ("Yes", "High"): 0.85,
        ("No", "Low"): 0.70,
        ("No", "High"): 0.10,
    },

    # Main outcome
    "MonthlyCostOverrun": {
        ("Yes", "Yes", "Yes"): 0.90,
        ("Yes", "Yes", "No"): 0.80,
        ("Yes", "No", "Yes"): 0.75,
        ("Yes", "No", "No"): 0.60,
        ("No", "Yes", "Yes"): 0.50,
        ("No", "Yes", "No"): 0.30,
        ("No", "No", "Yes"): 0.25,
        ("No", "No", "No"): 0.05,
    },

    # Evidence nodes
    "CostAnomalyAlert": {
        ("Yes",): 0.80,
        ("No",): 0.15,
    },

    # Updated ForecastVariance probabilities
    "ForecastVariance": {
        ("Yes", "Yes"): 0.84,
        ("Yes", "No"): 0.75,
        ("No", "Yes"): 0.30,
        ("No", "No"): 0.04,
    },
}


# --------------------------------------------------
# PART 2: Calculate probability of one complete story
# --------------------------------------------------

def probability_of_story(story, cpts=None):
    """
    Calculate the joint probability of one complete
    network configuration.

    Args:
        story (dict): States of all 10 nodes.

    Returns:
        float: Joint probability of the complete story.
    """
    if cpts is None:
        cpts = CPTS

    probability = 1.0

    for node in NODE_STATES:

        # Get the states of the parent nodes.
        parent_values = tuple(
            story[parent] for parent in PARENTS[node]
        )

        # Look up the probability of the first state.
        first_state_probability = cpts[node][parent_values]

        # Select the probability matching the node's state.
        if story[node] == NODE_STATES[node][0]:
            node_probability = first_state_probability
        else:
            node_probability = 1 - first_state_probability

        # Multiply the probability into the joint probability.
        probability *= node_probability

    return probability


# --------------------------------------------------
# PART 3: Answer a question
# --------------------------------------------------

def query(target, evidence, cpts=None):
    """
    Calculate the probability distribution of a target node
    given observed evidence.
    """

    # Create one total for each possible state of the target.
    totals = {
        state: 0.0 for state in NODE_STATES[target]
    }

    

    for combo in itertools.product(*NODE_STATES.values()):
        story = dict(zip(NODE_STATES.keys(), combo))

        # Skip stories that contradict the evidence.
        if any(story[node] != value
               for node, value in evidence.items()):
            continue

    

        totals[story[target]] += probability_of_story(story, cpts)

    # Normalize the probabilities.
    grand_total = sum(totals.values())

    result = {
        state: value / grand_total
        for state, value in totals.items()
    }

    return result


# --------------------------------------------------
# CHECKS
# --------------------------------------------------

if __name__ == "__main__":

    # All 1,024 stories must sum to 1.
    total = 0.0

    for combo in itertools.product(*NODE_STATES.values()):
        story = dict(zip(NODE_STATES.keys(), combo))
        total += probability_of_story(story)

    print("Sum of all stories:", total)

    # Test the new function.
    print(query("MonthlyCostOverrun", {}))
    print(query("MonthlyCostOverrun", {"CostAnomalyAlert": "Fired"}))

    print(query("MonthlyCostOverrun", {"CostAnomalyAlert": "Fired", "ForecastVariance": "High"}))
    print(query("MonthlyCostOverrun", {"CostAnomalyAlert": "Not_Fired", "ForecastVariance": "Normal"}))
    print(query("AutoscalingMisconfigured", {"ExcessComputeUsage": "Yes"}))
    print(query("AutoscalingMisconfigured", {"ExcessComputeUsage": "Yes", "TrafficSpike": "Yes"}))
    print(query("MonthlyCostOverrun", {"CostAnomalyAlert": "Fired", "ForecastVariance": "High", "GenAIWorkloadRunning": "Yes"}))