import json
import itertools
from pathlib import Path


# Basic JSON helpers

def load_json(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def save_json(data, path):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


# Selection helpers

def get_selected_kpis(decision_input):
    return [
        kpi for kpi in decision_input["kpis"]
        if kpi.get("selected") is True
    ]


def get_selected_decision_variables(decision_input):
    return [
        var for var in decision_input["decision_variables"]
        if var.get("selected") is True
    ]


# Candidate naming helpers

def safe_name(value):
    """Make values compact and safe for candidate names."""
    if value is None:
        return "None"

    return (
        str(value)
        .strip()
        .replace(" ", "_")
        .replace("|", "_")
        .replace("=", "-")
        .replace(",", "_")
        .replace("(", "")
        .replace(")", "")
        .replace("{", "")
        .replace("}", "")
        .replace("[", "")
        .replace("]", "")
        .replace("'", "")
        .replace('"', "")
        .replace(":", "-")
        .replace("/", "-")
        .replace("\\", "-")
    )


def format_distribution_for_name(distribution, alternative_index):
    """
    Create a unique and readable name component for a stochastic alternative.

    The previous implementation used only '<source>_dist_changed'. That caused
    different distribution alternatives for the same transition to receive the
    same candidate_name. The ranking step then collapsed those candidates.

    This function always includes the alternative index and the distribution
    parameters in the name.
    """
    if not isinstance(distribution, dict):
        return f"alt{alternative_index}_{safe_name(distribution)}"

    dist_type = (
        distribution.get("type")
        or distribution.get("distribution")
        or distribution.get("name")
        or "dist"
    )

    a = distribution.get("a")
    b = distribution.get("b")
    c = distribution.get("c")

    return (
        f"alt{alternative_index}_"
        f"{safe_name(dist_type)}"
        f"_a-{safe_name(a)}"
        f"_b-{safe_name(b)}"
        f"_c-{safe_name(c)}"
    )


# Candidate generation

def build_candidate_values(variable):
    """
    Build the list of values for one selected decision variable.

    Each returned item contains both:
    - value: the raw value passed to the simulation executor
    - display_value: the unique value used in candidate_name
    """
    variable_type = variable["variable_type"]

    if variable_type == "integer":
        values = variable.get("selected_values")
        if not values:
            raise ValueError(f"No selected_values defined for {variable['name']}.")

        return [
            {
                "variable_name": variable["name"],
                "source": variable["source"],
                "source_type": variable["source_type"],
                "variable_type": variable_type,
                "value": value,
                "display_value": safe_name(value),
                "alternative_index": idx,
            }
            for idx, value in enumerate(values, start=1)
        ]

    if variable_type == "stochastic_parameter":
        values = variable.get("alternative_values")
        if not values:
            raise ValueError(f"No alternative_values defined for {variable['name']}.")

        return [
            {
                "variable_name": variable["name"],
                "source": variable["source"],
                "source_type": variable["source_type"],
                "variable_type": variable_type,
                "value": value,
                "display_value": format_distribution_for_name(value, idx),
                "alternative_index": idx,
            }
            for idx, value in enumerate(values, start=1)
        ]

    raise ValueError(f"Unsupported variable type: {variable_type}")


def generate_policy_candidates(selected_variables):
    """
    Generate one candidate per Cartesian-product combination of selected values.

    Important fix:
    stochastic alternatives now get unique candidate names. Therefore
    candidate_001, candidate_002, ... no longer collapse later merely because
    they use the same transition source.
    """
    if not selected_variables:
        return [
            {
                "candidate_id": "candidate_001",
                "candidate_name": "baseline",
                "changes": {
                    "place_tokens": {},
                    "transition_distributions": {}
                },
                "assignments": []
            }
        ]

    value_lists = [build_candidate_values(var) for var in selected_variables]
    combinations = list(itertools.product(*value_lists))

    candidates = []

    for idx, combination in enumerate(combinations, start=1):
        changes = {
            "place_tokens": {},
            "transition_distributions": {}
        }

        assignments = []
        name_parts = []

        for item in combination:
            source = item["source"]
            source_type = item["source_type"]
            variable_type = item["variable_type"]
            value = item["value"]
            display_value = item["display_value"]
            alternative_index = item["alternative_index"]

            if variable_type == "integer" and source_type == "place":
                changes["place_tokens"][source] = value
                name_parts.append(f"{source}={display_value}")

            elif variable_type == "stochastic_parameter" and source_type == "transition":
                changes["transition_distributions"][source] = value
                name_parts.append(f"{source}_dist_{display_value}")

            else:
                name_parts.append(f"{source}={display_value}")

            assignments.append({
                "variable_name": item["variable_name"],
                "source": source,
                "source_type": source_type,
                "variable_type": variable_type,
                "value": value,
                "display_value": display_value,
                "alternative_index": alternative_index,
            })

        candidates.append({
            "candidate_id": f"candidate_{idx:03d}",
            "candidate_name": " | ".join(name_parts) if name_parts else "baseline",
            "changes": changes,
            "assignments": assignments,
        })

    return candidates


def generate_common_random_seeds(replications, base_seed=1000):
    return [base_seed + i for i in range(replications)]


def generate_experiment_tuples(decision_input):
    selected_kpis = get_selected_kpis(decision_input)
    selected_variables = get_selected_decision_variables(decision_input)

    settings = decision_input["experiment_settings"]

    horizon = settings["horizon"]
    replications = settings["replications"]
    time_unit = settings.get("time_unit", "hours")
    warm_up = settings.get("warm_up", 0)
    confidence_level = settings.get("confidence_level", 0.95)

    if horizon is None:
        raise ValueError("Experiment horizon must be defined.")

    if replications is None:
        raise ValueError("Number of replications must be defined.")

    candidates = generate_policy_candidates(selected_variables)
    seeds = generate_common_random_seeds(replications)

    experiment_tuples = []

    for candidate in candidates:
        w = {
            "tuple_id": f"w_{candidate['candidate_id']}",
            "model_reference": "parsed_pnml_model",
            "candidate": candidate,
            "simulation_settings": {
                "horizon": horizon,
                "time_unit": time_unit,
                "warm_up": warm_up,
                "replications": replications,
                "confidence_level": confidence_level,
                "seeds": seeds
            },
            "kpis": selected_kpis,
            "evaluation": decision_input["evaluation"]
        }

        experiment_tuples.append(w)

    experiment_plan = {
        "decision_problem": decision_input["decision_problem"],
        "number_of_candidates": len(candidates),
        "number_of_replications_per_candidate": replications,
        "total_simulation_runs": len(candidates) * replications,
        "experiment_tuples": experiment_tuples
    }

    return experiment_plan


if __name__ == "__main__":
    input_path = Path("completed_decision_input.json")
    output_path = Path("output/experiment_tuple_set_W.json")
    output_path.parent.mkdir(parents=True, exist_ok=True)

    decision_input = load_json(input_path)
    experiment_plan = generate_experiment_tuples(decision_input)

    save_json(experiment_plan, output_path)

    print("Experiment tuple set W generated.")
    print(f"Candidates: {experiment_plan['number_of_candidates']}")
    print(f"Replications per candidate: {experiment_plan['number_of_replications_per_candidate']}")
    print(f"Total simulation runs: {experiment_plan['total_simulation_runs']}")
    print(f"Saved to: {output_path}")
