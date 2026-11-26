import sys
import io
import re
import json
import random
from pathlib import Path
from contextlib import redirect_stdout
from collections import Counter, defaultdict

import numpy as np
import pandas as pd


# Find the bundled PySPN (components/)

CURRENT_DIR = Path(__file__).resolve().parent

candidate_paths = [
    CURRENT_DIR,
    CURRENT_DIR.parent,
    CURRENT_DIR.parent / "pyspn",
    CURRENT_DIR.parent.parent,
    CURRENT_DIR.parent.parent / "pyspn"
]

components_path_found = None

for path in candidate_paths:
    if (path / "components").exists():
        components_path_found = path
        sys.path.insert(0, str(path))
        break

if components_path_found is None:
    print("Could not find a folder containing 'components'.")
    print("Checked these paths:")
    for path in candidate_paths:
        print(" -", path)
    raise ModuleNotFoundError("No module named 'components'")

print("Using PySPN path:", components_path_found)

from components.spn_simulate import simulate
from pnml_to_decision_schema import parse_pnml_to_spn_and_metadata


# Basic JSON helpers

def load_json(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def save_csv(df, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(path, index=False)


# Protocol parsing

def parse_token_count(raw_value):
    raw_value = raw_value.strip()

    if raw_value == "[]":
        return 0

    if "Token(" in raw_value:
        return raw_value.count("Token(")

    try:
        return int(raw_value)
    except ValueError:
        return 0


def parse_simulation_output(output_text, horizon):
    """
    Parses the printed PySPN protocol.

    Extracts:
    - transition firing counts
    - marking timeline
    - final markings
    - max tokens
    - time in non-empty state
    - time-average marking
    """

    # Transition firing counts
    fired_transitions = re.findall(
        r"^Transition (.*?) fires at time",
        output_text,
        flags=re.MULTILINE
    )

    event_counts = Counter(fired_transitions)

    # Marking timeline
    timeline = []
    current_time = None
    current_marking = None

    for line in output_text.splitlines():
        line = line.strip()

        marking_match = re.match(r"^Marking at time ([0-9.]+)", line)
        if marking_match:
            if current_time is not None and current_marking is not None:
                timeline.append((current_time, current_marking))

            current_time = float(marking_match.group(1))
            current_marking = {}
            continue

        if current_marking is not None and line.startswith("Place "):
            place_match = re.match(r"^Place (.*?), #tokens:\s*(.*)$", line)
            if place_match:
                place_name = place_match.group(1).strip()
                token_count = parse_token_count(place_match.group(2))
                current_marking[place_name] = token_count

    if current_time is not None and current_marking is not None:
        timeline.append((current_time, current_marking))

    if not timeline:
        raise ValueError("No marking timeline could be parsed from PySPN output.")

    # Keep only markings at or before horizon
    timeline = [(t, m) for t, m in timeline if t <= horizon]

    if not timeline:
        raise ValueError("No valid markings before the simulation horizon.")

    # Integrate markings over time
    token_time = defaultdict(float)
    nonempty_time = defaultdict(float)
    max_tokens = defaultdict(int)

    for idx, (time_now, marking) in enumerate(timeline):
        if idx + 1 < len(timeline):
            time_next = timeline[idx + 1][0]
        else:
            time_next = horizon

        dt = max(0.0, min(time_next, horizon) - min(time_now, horizon))

        for place_name, token_count in marking.items():
            token_time[place_name] += token_count * dt

            if token_count > 0:
                nonempty_time[place_name] += dt

            max_tokens[place_name] = max(max_tokens[place_name], token_count)

    final_marking = timeline[-1][1]

    time_average_marking = {
        place_name: value / horizon
        for place_name, value in token_time.items()
    }

    return {
        "event_counts": dict(event_counts),
        "final_marking": dict(final_marking),
        "max_tokens": dict(max_tokens),
        "time_in_state": dict(nonempty_time),
        "time_average_marking": dict(time_average_marking)
    }


# KPI extraction

def extract_kpi_value(parsed_output, kpi):
    source = kpi["source"]
    aggregation = kpi["aggregation"]

    if aggregation == "event_count":
        return parsed_output["event_counts"].get(source, 0)

    if aggregation == "final_marking":
        return parsed_output["final_marking"].get(source, 0)

    if aggregation == "max_tokens":
        return parsed_output["max_tokens"].get(source, 0)

    if aggregation == "time_in_state":
        return parsed_output["time_in_state"].get(source, 0.0)

    if aggregation == "time_average_marking":
        return parsed_output["time_average_marking"].get(source, 0.0)

    raise ValueError(f"Unsupported KPI aggregation: {aggregation}")


# Simulation execution

def run_single_replication(pnml_file, tuple_item, seed):
    random.seed(seed)
    np.random.seed(seed)

    horizon = tuple_item["simulation_settings"]["horizon"]
    candidate = tuple_item["candidate"]
    changes = candidate.get("changes", {})

    place_token_overrides = changes.get("place_tokens", {})
    transition_distribution_overrides = changes.get("transition_distributions", {})

    spn_model, _ = parse_pnml_to_spn_and_metadata(
        pnml_file,
        place_token_overrides=place_token_overrides,
        transition_distribution_overrides=transition_distribution_overrides
    )

    if spn_model is None:
        raise RuntimeError(
            "PySPN model could not be created because the 'components' package was not found. "
            "Check that the script can access the folder containing the PySPN 'components' directory."
        )

    # PySPN writes its protocol to ./output/protocols/ and fails if the folder
    # does not exist.
    Path("output/protocols").mkdir(parents=True, exist_ok=True)
    Path("output/event_logs").mkdir(parents=True, exist_ok=True)

    buffer = io.StringIO()

    with redirect_stdout(buffer):
        simulate(
            spn_model,
            max_time=horizon,
            verbosity=3,
            protocol=True
        )

    output_text = buffer.getvalue()
    parsed_output = parse_simulation_output(output_text, horizon)

    result = {
        "tuple_id": tuple_item["tuple_id"],
        "candidate_id": candidate["candidate_id"],
        "candidate_name": candidate["candidate_name"],
        "seed": seed,
        "horizon": horizon
    }

    for kpi in tuple_item["kpis"]:
        kpi_value = extract_kpi_value(parsed_output, kpi)
        result[kpi["name"]] = kpi_value

    return result


def run_experiment_plan(pnml_file, experiment_plan):
    all_results = []

    for tuple_item in experiment_plan["experiment_tuples"]:
        candidate_name = tuple_item["candidate"]["candidate_name"]
        candidate_id = tuple_item["candidate"]["candidate_id"]
        seeds = tuple_item["simulation_settings"]["seeds"]

        print(f"\nRunning candidate: {candidate_id} | {candidate_name}")
        print(f"Replications: {len(seeds)}")

        for rep_idx, seed in enumerate(seeds, start=1):
            result = run_single_replication(
                pnml_file=pnml_file,
                tuple_item=tuple_item,
                seed=seed
            )
            result["replication"] = rep_idx
            all_results.append(result)

            if rep_idx % 10 == 0:
                print(f"  completed {rep_idx}/{len(seeds)} replications")

    return pd.DataFrame(all_results)


# Aggregation and ranking

def compute_confidence_half_width(values, confidence_level=0.95):
    values = pd.Series(values).dropna()

    n = len(values)
    if n <= 1:
        return 0.0

    std = values.std(ddof=1)

    # Normal approximation with the 95% quantile. The confidence level is not
    # used yet (see "Current limitations" in the README).
    z = 1.96

    return z * std / np.sqrt(n)


def summarize_results(replication_df, experiment_plan):
    """
    Summarize replication-level KPI results per generated candidate.

    Important fix:
    The previous implementation grouped only by candidate_name. If two different
    candidate IDs had the same name, they were merged into one summary/ranking
    row. This version groups by tuple_id, candidate_id, and candidate_name.
    """
    if replication_df.empty:
        return pd.DataFrame()

    selected_kpis = experiment_plan["experiment_tuples"][0]["kpis"]
    confidence_level = experiment_plan["experiment_tuples"][0]["simulation_settings"]["confidence_level"]

    groupby_cols = ["tuple_id", "candidate_id", "candidate_name"]
    missing_cols = [col for col in groupby_cols if col not in replication_df.columns]
    if missing_cols:
        raise ValueError(
            f"replication_df is missing required grouping columns: {missing_cols}"
        )

    summary_rows = []

    for group_values, group in replication_df.groupby(groupby_cols, sort=False):
        tuple_id, candidate_id, candidate_name = group_values

        row = {
            "tuple_id": tuple_id,
            "candidate_id": candidate_id,
            "candidate_name": candidate_name,
            "replications": len(group)
        }

        for kpi in selected_kpis:
            kpi_name = kpi["name"]

            if kpi_name not in group.columns:
                row[f"{kpi_name}_mean"] = np.nan
                row[f"{kpi_name}_median"] = np.nan
                row[f"{kpi_name}_std"] = np.nan
                row[f"{kpi_name}_ci_half_width"] = np.nan
                continue

            values = pd.to_numeric(group[kpi_name], errors="coerce")

            row[f"{kpi_name}_mean"] = values.mean()
            row[f"{kpi_name}_median"] = values.median()
            row[f"{kpi_name}_std"] = values.std(ddof=1)
            row[f"{kpi_name}_ci_half_width"] = compute_confidence_half_width(
                values,
                confidence_level=confidence_level
            )

        summary_rows.append(row)

    return pd.DataFrame(summary_rows)


def rank_candidates(summary_df, experiment_plan):
    selected_kpis = experiment_plan["experiment_tuples"][0]["kpis"]
    evaluation = experiment_plan["experiment_tuples"][0].get("evaluation", {})
    normalize_kpis = evaluation.get("normalize_kpis", True)

    ranked_df = summary_df.copy()
    ranked_df["weighted_score"] = 0.0

    total_weight = sum(kpi.get("weight", 0.0) for kpi in selected_kpis)

    if total_weight == 0:
        raise ValueError("Total KPI weight is 0. Cannot rank candidates.")

    for kpi in selected_kpis:
        kpi_name = kpi["name"]
        direction = kpi["direction"]
        weight = kpi["weight"] / total_weight

        col = f"{kpi_name}_mean"

        if col not in ranked_df.columns:
            continue

        values = pd.to_numeric(ranked_df[col], errors="coerce")

        if normalize_kpis:
            min_value = values.min()
            max_value = values.max()

            if pd.isna(min_value) or pd.isna(max_value) or max_value == min_value:
                normalized = pd.Series([1.0] * len(ranked_df), index=ranked_df.index)
            else:
                if direction == "maximize":
                    normalized = (values - min_value) / (max_value - min_value)
                elif direction == "minimize":
                    normalized = (max_value - values) / (max_value - min_value)
                else:
                    normalized = pd.Series([0.0] * len(ranked_df), index=ranked_df.index)
        else:
            if direction == "maximize":
                normalized = values.fillna(0.0)
            elif direction == "minimize":
                normalized = -values.fillna(0.0)
            else:
                normalized = pd.Series([0.0] * len(ranked_df), index=ranked_df.index)

        ranked_df[f"{kpi_name}_normalized"] = normalized
        ranked_df["weighted_score"] += weight * normalized

    sort_cols = ["weighted_score"]
    ascending = [False]

    if "candidate_id" in ranked_df.columns:
        sort_cols.append("candidate_id")
        ascending.append(True)

    ranked_df = ranked_df.sort_values(sort_cols, ascending=ascending).reset_index(drop=True)
    ranked_df["rank"] = range(1, len(ranked_df) + 1)

    # rank and candidate columns first
    leading_cols = [
        col for col in ["rank", "tuple_id", "candidate_id", "candidate_name", "replications", "weighted_score"]
        if col in ranked_df.columns
    ]
    other_cols = [col for col in ranked_df.columns if col not in leading_cols]
    ranked_df = ranked_df[leading_cols + other_cols]

    return ranked_df


# Main
def execute_experiment_pipeline(pnml_file, experiment_plan_file, output_dir="output"):
    """
    Executes a generated experiment tuple set W using PySPN.

    Inputs:
    - pnml_file: path to the PNML file
    - experiment_plan_file: path to experiment_tuple_set_W.json
    - output_dir: folder where CSV results are saved

    Outputs:
    - replication_df
    - summary_df
    - ranked_df
    """

    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    experiment_plan = load_json(experiment_plan_file)

    replication_df = run_experiment_plan(
        pnml_file=pnml_file,
        experiment_plan=experiment_plan
    )

    summary_df = summarize_results(replication_df, experiment_plan)
    ranked_df = rank_candidates(summary_df, experiment_plan)

    print("Unique candidate IDs in replication_df:", replication_df["candidate_id"].nunique())
    print("Unique candidate names in replication_df:", replication_df["candidate_name"].nunique())
    print("Rows in summary_df:", len(summary_df))
    print("Rows in ranked_df:", len(ranked_df))

    save_csv(replication_df, output_dir / "replication_results.csv")
    save_csv(summary_df, output_dir / "candidate_summary.csv")
    save_csv(ranked_df, output_dir / "candidate_ranking.csv")

    return replication_df, summary_df, ranked_df


if __name__ == "__main__":
    PNML_FILE = "examples/case_study_model.pnml"
    EXPERIMENT_PLAN_FILE = "output/experiment_tuple_set_W.json"

    OUTPUT_DIR = Path("output")
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    experiment_plan = load_json(EXPERIMENT_PLAN_FILE)

    replication_df = run_experiment_plan(
        pnml_file=PNML_FILE,
        experiment_plan=experiment_plan
    )

    summary_df = summarize_results(replication_df, experiment_plan)
    ranked_df = rank_candidates(summary_df, experiment_plan)

    save_csv(replication_df, OUTPUT_DIR / "replication_results.csv")
    save_csv(summary_df, OUTPUT_DIR / "candidate_summary.csv")
    save_csv(ranked_df, OUTPUT_DIR / "candidate_ranking.csv")

    print("\nExperiment execution completed.")
    print(f"Saved replication results to: {OUTPUT_DIR / 'replication_results.csv'}")
    print(f"Saved candidate summary to: {OUTPUT_DIR / 'candidate_summary.csv'}")
    print(f"Saved candidate ranking to: {OUTPUT_DIR / 'candidate_ranking.csv'}")

    print("\nCandidate ranking:")
    display_cols = [col for col in ["rank", "candidate_id", "candidate_name", "weighted_score"] if col in ranked_df.columns]
    print(ranked_df[display_cols])
