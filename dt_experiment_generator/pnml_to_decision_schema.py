import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path


# Optional PNML-SPN profile validator

try:
    from pnml_profile_validator import validate_supported_pnml_spn_profile
except ImportError:
    def validate_supported_pnml_spn_profile(metadata, model_interface):
        return {
            "is_supported": True,
            "status": "supported_with_warnings",
            "errors": [],
            "warnings": [
                "pnml_profile_validator.py was not found. Validation was skipped."
            ],
            "summary": {
                "number_of_places": len(metadata.get("places", [])),
                "number_of_transitions": len(metadata.get("transitions", [])),
                "number_of_arcs": len(metadata.get("arcs", [])),
                "number_of_timed_transitions": len(
                    [t for t in metadata.get("transitions", []) if t.get("type") == "T"]
                ),
                "number_of_immediate_transitions": len(
                    [t for t in metadata.get("transitions", []) if t.get("type") == "I"]
                ),
                "number_of_stochastic_parameters": len(
                    model_interface.get("stochastic_parameters", [])
                ),
                "number_of_candidate_kpis": len(
                    model_interface.get("candidate_kpis", [])
                ),
                "number_of_candidate_decision_variables": len(
                    model_interface.get("candidate_decision_variables", [])
                )
            }
        }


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
    spn = None
    print(
        "Warning: PySPN components not found. "
        "Metadata extraction will still work, but simulation execution will fail."
    )
else:
    from components import spn
    print("Using PySPN path:", components_path_found)


PNML_NS = {"pnml": "http://www.pnml.org/version-2009/grammar/pnml"}


# XML helper functions

def find_elements(root, tag_name):
    """
    Find PNML elements with or without XML namespaces.
    """
    elements = root.findall(f".//pnml:{tag_name}", PNML_NS)

    if not elements:
        elements = root.findall(f".//{tag_name}")

    if not elements:
        elements = root.findall(f".//{{*}}{tag_name}")

    return elements


def find_child(element, path_with_namespace, path_without_namespace=None):
    found = element.find(path_with_namespace, PNML_NS)

    if found is not None:
        return found

    if path_without_namespace is not None:
        found = element.find(path_without_namespace)

        if found is not None:
            return found

    return None


def get_text(element, path, namespace=PNML_NS, default=None):
    """
    Get text using a namespace-aware path first, then a non-namespace path.
    """
    found = element.find(path, namespace)

    if found is None:
        non_namespace_path = path.replace("pnml:", "")
        found = element.find(non_namespace_path)

    if found is None or found.text is None:
        return default

    return found.text.strip()


def get_name_text(element, default=None):
    """
    Get a PNML name text. Falls back to the supplied default.
    """
    value = get_text(element, "pnml:name/pnml:text", default=None)

    if value is not None:
        return value

    value = get_text(element, ".//pnml:text", default=None)

    if value is not None:
        return value

    return default


def get_float_param(params, path, namespace=PNML_NS, default=0.0):
    text = get_text(params, path, namespace, default=None)

    if text is None:
        return default

    try:
        return float(text)
    except ValueError:
        return default


def get_attr_float(element, attr_names, default=0.0):
    """
    Read the first available numeric attribute from a list of possible names.
    Example: ["c", "scale"] allows both c="..." and scale="...".
    """
    for attr_name in attr_names:
        value = element.get(attr_name)

        if value is not None:
            try:
                return float(value)
            except ValueError:
                return default

    return default


def parse_arc_multiplicity(element, namespace=PNML_NS):
    """
    Parse arc multiplicity from either nested inscription text or attributes.
    Defaults to 1.
    """
    multiplicity_text = get_text(
        element,
        "pnml:inscription/pnml:text",
        namespace,
        default=None
    )

    if multiplicity_text is None:
        multiplicity_text = (
            element.get("multiplicity")
            or element.get("weight")
            or "1"
        )

    try:
        return int(float(multiplicity_text))
    except ValueError:
        return 1


def normalize_arc_type(arc_type):
    if arc_type is None:
        return None

    arc_type = str(arc_type).strip().lower()

    if arc_type in ["input", "normal", "place_to_transition", "p2t"]:
        return "input"

    if arc_type in ["output", "transition_to_place", "t2p"]:
        return "output"

    if arc_type in ["inhibitor", "inhibitorarc", "inhibitor_arc"]:
        return "inhibitor"

    return arc_type


def infer_arc_type(element, source_id, target_id, places_dict, transitions_dict):
    """
    Infer arc type if the PNML file does not explicitly provide it.

    place -> transition = input arc
    transition -> place = output arc
    explicit inhibitor arcs are still respected
    """
    explicit_type = (
        element.get("type")
        or element.get("arc_type")
        or element.get("arctype")
    )

    arc_type = normalize_arc_type(explicit_type)

    if arc_type is not None:
        return arc_type

    if source_id in places_dict and target_id in transitions_dict:
        return "input"

    if source_id in transitions_dict and target_id in places_dict:
        return "output"

    return None


# Label normalisation

def normalize_label(text):
    """
    Normalize labels so that different naming styles become easier to match.

    Examples:
    - finished_products -> finished products
    - FinishedProducts -> finished products
    - machine-1-down-state -> machine 1 down state
    """
    if text is None:
        return ""

    text = str(text)
    text = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", text)   # FinishedProducts -> Finished Products
    text = re.sub(r"[_\-/]+", " ", text)
    text = re.sub(r"[^a-zA-Z0-9\s]", " ", text)
    text = re.sub(r"\s+", " ", text).strip().lower()

    return text


def contains_any(label, keywords):
    return any(keyword in label for keyword in keywords)


# Distribution parser

def parse_distribution(element, namespace=PNML_NS):
    """
    Supports two PNML encoding styles.

    1. Nested distribution:
       <distribution>
         <type>lognorm</type>
         <parameters>
           <a>...</a>
           <b>...</b>
           <c>...</c>
         </parameters>
       </distribution>

    2. Attribute-based distribution:
       <transition type="T" distribution="lognorm" a="..." b="..." c="...">

    Also supports immediate transition weights as either:
       <weight>...</weight>
    or:
       weight="..."
    """

    # nested style: <distribution><type>...</type><parameters>...</parameters></distribution>

    dist_elem = element.find(".//pnml:distribution", namespace)

    if dist_elem is None:
        dist_elem = element.find(".//distribution")

    if dist_elem is not None:
        dist_type = get_text(dist_elem, "pnml:type", namespace, default=None)

        if dist_type is None:
            dist_type = get_text(dist_elem, "type", namespace, default=None)

        params = dist_elem.find("pnml:parameters", namespace)

        if params is None:
            params = dist_elem.find("parameters")

        if params is None:
            return {
                "type": dist_type,
                "a": 0.0,
                "b": 0.0,
                "c": 0.0
            }

        return {
            "type": dist_type,
            "a": get_float_param(params, "pnml:a", namespace),
            "b": get_float_param(params, "pnml:b", namespace),
            "c": get_float_param(params, "pnml:c", namespace)
        }

    # attribute style: <transition distribution="lognorm" a="..." b="..." c="...">
    attr_dist_type = (
        element.get("distribution")
        or element.get("dist")
        or element.get("distribution_type")
    )

    if attr_dist_type is not None:
        dist_type = attr_dist_type.strip()

        return {
            "type": dist_type,
            "a": get_attr_float(element, ["a", "shape"], default=0.0),
            "b": get_attr_float(element, ["b", "loc"], default=0.0),
            "c": get_attr_float(element, ["c", "scale"], default=0.0)
        }

    # nested style: <weight>...</weight>

    weight_elem = element.find(".//pnml:weight", namespace)

    if weight_elem is None:
        weight_elem = element.find(".//weight")

    if weight_elem is not None and weight_elem.text is not None:
        try:
            return {
                "type": "weight",
                "a": float(weight_elem.text),
                "b": 0.0,
                "c": 0.0
            }
        except ValueError:
            return None

    # attribute style: <transition type="I" weight="0.5">
    attr_weight = element.get("weight")

    if attr_weight is not None:
        try:
            return {
                "type": "weight",
                "a": float(attr_weight),
                "b": 0.0,
                "c": 0.0
            }
        except ValueError:
            return None

    return None


# Role inference

def infer_place_role(label):
    label_norm = normalize_label(label)

    output_keywords = [
        "finished",
        "completed",
        "complete product",
        "complete products",
        "completed product",
        "completed products",
        "final product",
        "final products",
        "final output",
        "output",
        "delivered",
        "delivery",
        "livra",
        "good product",
        "good products",
        "good unit",
        "good units",
        "accepted product",
        "accepted products",
        "accepted unit",
        "accepted units",
        "ok product",
        "ok products",
        "ok unit",
        "ok units"
    ]

    quality_loss_keywords = [
        "scrap",
        "waste",
        "reject",
        "rejected",
        "defect",
        "defects",
        "defective",
        "nonconforming",
        "non conforming",
        "failed product",
        "failed products",
        "failed unit",
        "failed units",
        "bad product",
        "bad products",
        "bad unit",
        "bad units",
        "nok"
    ]

    downtime_keywords = [
        "down",
        "failed state",
        "failure state",
        "broken",
        "unavailable",
        "out of service",
        "stopped due to failure",
        "machine failure"
    ]

    resource_keywords = [
        "technician",
        "operator",
        "worker",
        "labor",
        "staff",
        "mechanic",
        "repair crew",
        "maintenance crew",
        "resource",
        "server",
        "station",
        "machine",
        "tool",
        "robot",
        "line"
    ]

    resource_available_keywords = [
        "standby",
        "idle",
        "available",
        "free",
        "ready"
    ]

    buffer_keywords = [
        "queue",
        "buffer",
        "wip",
        "backlog",
        "waiting",
        "storage",
        "inventory",
        "arrival",
        "arrivals",
        "incoming",
        "input",
        "raw",
        "batch",
        "part a",
        "part b",
        "intermediate"
    ]

    process_keywords = [
        "processing",
        "process",
        "machining",
        "filling",
        "sealing",
        "assembly",
        "assembling",
        "inspection",
        "testing",
        "packaging",
        "painting",
        "cutting",
        "drilling",
        "welding",
        "repairing",
        "maintenance in progress",
        "busy"
    ]

    # Priority order matters.
    if contains_any(label_norm, quality_loss_keywords):
        return "candidate_quality_kpi"

    if contains_any(label_norm, downtime_keywords):
        return "candidate_downtime_state"

    if contains_any(label_norm, output_keywords):
        return "candidate_output_kpi"

    if (
        contains_any(label_norm, resource_keywords)
        and contains_any(label_norm, resource_available_keywords)
    ):
        return "candidate_resource"

    if contains_any(label_norm, [
        "technician available",
        "operator available",
        "worker available",
        "mechanic available"
    ]):
        return "candidate_resource"

    if contains_any(label_norm, buffer_keywords):
        return "candidate_buffer_kpi"

    if contains_any(label_norm, process_keywords):
        return "candidate_process_state"

    return "unknown"


def infer_transition_role(name):
    name_norm = normalize_label(name)

    arrival_keywords = [
        "arrival",
        "arrive",
        "new batch",
        "new order",
        "order arrival",
        "incoming",
        "input arrival",
        "demand",
        "release order"
    ]

    start_keywords = [
        "start",
        "begin",
        "launch",
        "enter",
        "move to",
        "send to"
    ]

    completion_keywords = [
        "complete",
        "completes",
        "completed",
        "finish",
        "finishes",
        "finished",
        "end",
        "done",
        "delivered",
        "livra"
    ]

    failure_keywords = [
        "fail",
        "failure",
        "breakdown",
        "break down",
        "fault",
        "stop due to failure",
        "machine stops"
    ]

    repair_keywords = [
        "repair",
        "fix",
        "restore",
        "recovery",
        "recovered"
    ]

    maintenance_keywords = [
        "maintenance",
        "preventive maintenance",
        "pm",
        "service",
        "servicing"
    ]

    quality_pass_keywords = [
        "quality passed",
        "inspection passed",
        "pass",
        "accepted",
        "ok",
        "good"
    ]

    quality_fail_keywords = [
        "quality failed",
        "inspection failed",
        "fail quality",
        "reject",
        "rejected",
        "scrap",
        "defect",
        "defective",
        "nok"
    ]

    production_keywords = [
        "machining",
        "processing",
        "filling",
        "sealing",
        "assembly",
        "inspection",
        "packaging",
        "cutting",
        "welding",
        "painting",
        "drilling"
    ]

    # Priority order matters.
    if contains_any(name_norm, failure_keywords):
        return "candidate_failure_transition"

    if contains_any(name_norm, repair_keywords):
        return "candidate_repair_transition"

    if contains_any(name_norm, maintenance_keywords):
        return "candidate_maintenance_transition"

    if contains_any(name_norm, arrival_keywords):
        return "candidate_arrival_transition"

    if contains_any(name_norm, quality_fail_keywords):
        return "candidate_quality_fail_transition"

    if contains_any(name_norm, quality_pass_keywords):
        return "candidate_quality_pass_transition"

    if contains_any(name_norm, completion_keywords):
        return "candidate_completion_transition"

    if contains_any(name_norm, start_keywords):
        return "candidate_start_transition"

    if contains_any(name_norm, production_keywords):
        return "candidate_process_transition"

    return "unknown"


# PNML parser: A -> M + metadata

def parse_pnml_to_spn_and_metadata(
    pnml_path,
    place_token_overrides=None,
    transition_distribution_overrides=None
):
    print(f"\nParsing PNML file: {pnml_path}")

    if place_token_overrides is None:
        place_token_overrides = {}

    if transition_distribution_overrides is None:
        transition_distribution_overrides = {}

    tree = ET.parse(pnml_path)
    root = tree.getroot()

    metadata = {
        "places": [],
        "transitions": [],
        "arcs": [],
        "warnings": []
    }

    places_dict = {}
    transitions_dict = {}

    spn_model = spn.SPN() if spn is not None else None

    # Places

    print("Parsing places.")

    for element in find_elements(root, "place"):
        place_id = element.get("id")

        label = get_name_text(element, default=place_id)

        initial_marking_text = get_text(
            element,
            "pnml:initialMarking/pnml:text",
            default=None
        )

        if initial_marking_text is None:
            initial_marking_text = element.get("initialMarking") or element.get("initial_marking") or "0"

        try:
            initial_tokens = int(float(initial_marking_text))
        except ValueError:
            initial_tokens = 0
            metadata["warnings"].append(
                f"Place '{label}' has invalid initial marking. Defaulted to 0."
            )

        if label in place_token_overrides:
            initial_tokens = int(place_token_overrides[label])

        place_obj = None

        if spn is not None:
            place_obj = spn.Place(label, initial_tokens)
            spn_model.add_place(place_obj)

        places_dict[place_id] = place_obj

        metadata["places"].append({
            "id": place_id,
            "label": label,
            "initial_tokens": initial_tokens,
            "inferred_role": infer_place_role(label)
        })

    # Transitions

    print("Parsing transitions.")

    for element in find_elements(root, "transition"):
        transition_id = element.get("id")
        transition_type = element.get("type") or element.get("t_type")

        name = get_name_text(element, default=transition_id)

        distribution = parse_distribution(element)

        if name in transition_distribution_overrides:
            distribution = transition_distribution_overrides[name]

        if transition_type == "T" and distribution is None:
            metadata["warnings"].append(
                f"Timed transition '{name}' has no distribution."
            )

        if transition_type == "I":
            if distribution is None:
                metadata["warnings"].append(
                    f"Immediate transition '{name}' has no weight."
                )
            elif distribution.get("type") != "weight":
                metadata["warnings"].append(
                    f"Immediate transition '{name}' has a non-weight distribution."
                )

        if transition_type not in ["T", "I"]:
            metadata["warnings"].append(
                f"Transition '{name}' has missing or unknown type: {transition_type}."
            )

        transition_obj = None

        if spn is not None:
            transition_obj = spn.Transition(name, transition_type)

            if transition_type == "T" and distribution is not None:
                transition_obj.set_distribution(
                    distribution["type"],
                    distribution["a"],
                    distribution["b"],
                    distribution["c"]
                )

            elif transition_type == "I":
                if distribution is not None and distribution.get("type") == "weight":
                    transition_obj.set_weight(distribution["a"])

            spn_model.add_transition(transition_obj)

        transitions_dict[transition_id] = transition_obj

        metadata["transitions"].append({
            "id": transition_id,
            "name": name,
            "type": transition_type,
            "distribution": distribution,
            "inferred_role": infer_transition_role(name)
        })

    # Arcs

    print("Parsing arcs.")

    for element in find_elements(root, "arc"):
        source_id = element.get("source")
        target_id = element.get("target")

        arc_type = infer_arc_type(
            element=element,
            source_id=source_id,
            target_id=target_id,
            places_dict=places_dict,
            transitions_dict=transitions_dict
        )

        multiplicity = parse_arc_multiplicity(element)

        if arc_type is None:
            metadata["warnings"].append(
                f"Arc {source_id} -> {target_id} has missing or unknown type and could not be inferred."
            )

        if spn is not None:
            source = places_dict.get(source_id) or transitions_dict.get(source_id)
            target = places_dict.get(target_id) or transitions_dict.get(target_id)

            if source is None or target is None:
                metadata["warnings"].append(
                    f"Arc {source_id} -> {target_id} references a missing source or target."
                )
            else:
                if arc_type == "input":
                    spn_model.add_input_arc(source, target, multiplicity)

                elif arc_type == "output":
                    spn_model.add_output_arc(source, target, multiplicity)

                elif arc_type == "inhibitor":
                    # PySPN expects transition first and place second here.
                    spn_model.add_inhibitor_arc(target, source, multiplicity)

                else:
                    metadata["warnings"].append(
                        f"Arc {source_id} -> {target_id} has unsupported type: {arc_type}."
                    )

        metadata["arcs"].append({
            "source": source_id,
            "target": target_id,
            "type": arc_type,
            "multiplicity": multiplicity
        })

    print("PNML parsing completed.")

    return spn_model, metadata


# Model interface extractor: metadata -> Γ

def extract_model_interface(metadata):
    model_interface = {
        "candidate_kpis": [],
        "candidate_decision_variables": [],
        "candidate_resources": [],
        "candidate_states": [],
        "candidate_events": [],
        "stochastic_parameters": [],
        "warnings": list(metadata.get("warnings", []))
    }

    # Places -> states, KPIs, resources, decision variables

    for place in metadata["places"]:
        role = place["inferred_role"]

        if role == "candidate_output_kpi":
            model_interface["candidate_kpis"].append({
                "name": f"final_tokens_in_{place['label']}",
                "source_type": "place",
                "source": place["label"],
                "suggested_aggregation": "final_marking",
                "suggested_direction": "maximize",
                "reason": "Place name suggests completed or finished output."
            })

        elif role == "candidate_quality_kpi":
            model_interface["candidate_kpis"].append({
                "name": f"final_tokens_in_{place['label']}",
                "source_type": "place",
                "source": place["label"],
                "suggested_aggregation": "final_marking",
                "suggested_direction": "minimize",
                "reason": "Place name suggests scrap, waste, rejected, or defective output."
            })

        elif role == "candidate_buffer_kpi":
            model_interface["candidate_kpis"].append({
                "name": f"average_tokens_in_{place['label']}",
                "source_type": "place",
                "source": place["label"],
                "suggested_aggregation": "time_average_marking",
                "suggested_direction": "minimize",
                "reason": "Place name suggests a queue, buffer, WIP, backlog, or inventory state."
            })

        elif role == "candidate_process_state":
            model_interface["candidate_kpis"].append({
                "name": f"time_in_{place['label']}",
                "source_type": "place",
                "source": place["label"],
                "suggested_aggregation": "time_in_state",
                "suggested_direction": "context-dependent",
                "reason": "Place name suggests a processing, busy, inspection, repair, or production state."
            })

        elif role == "candidate_downtime_state":
            model_interface["candidate_kpis"].append({
                "name": f"time_in_{place['label']}",
                "source_type": "place",
                "source": place["label"],
                "suggested_aggregation": "time_in_state",
                "suggested_direction": "minimize",
                "reason": "Place name suggests downtime, failure, or unavailable state."
            })

        elif role == "candidate_resource":
            model_interface["candidate_resources"].append({
                "name": place["label"],
                "source_type": "place",
                "initial_capacity": place["initial_tokens"]
            })

            model_interface["candidate_kpis"].append({
                "name": f"time_in_{place['label']}",
                "source_type": "place",
                "source": place["label"],
                "suggested_aggregation": "time_in_state",
                "suggested_direction": "context-dependent",
                "reason": "Place name suggests an idle or available resource state."
            })

            model_interface["candidate_decision_variables"].append({
                "name": f"{place['label']}_capacity",
                "source_type": "place",
                "source": place["label"],
                "variable_type": "integer",
                "current_value": place["initial_tokens"],
                "suggested_values": [
                    place["initial_tokens"],
                    place["initial_tokens"] + 1
                ],
                "reason": "Place name suggests a configurable resource capacity."
            })

        model_interface["candidate_states"].append({
            "name": place["label"],
            "source_type": "place",
            "initial_tokens": place["initial_tokens"],
            "inferred_role": role
        })

    # Transitions -> events, KPIs, stochastic parameters

    for transition in metadata["transitions"]:
        role = transition["inferred_role"]

        model_interface["candidate_events"].append({
            "name": transition["name"],
            "source_type": "transition",
            "transition_type": transition["type"],
            "inferred_role": role
        })

        if role == "candidate_completion_transition":
            model_interface["candidate_kpis"].append({
                "name": f"count_{transition['name']}",
                "source_type": "transition",
                "source": transition["name"],
                "suggested_aggregation": "event_count",
                "suggested_direction": "maximize",
                "reason": "Transition name suggests completed output or throughput."
            })

        elif role == "candidate_quality_pass_transition":
            model_interface["candidate_kpis"].append({
                "name": f"count_{transition['name']}",
                "source_type": "transition",
                "source": transition["name"],
                "suggested_aggregation": "event_count",
                "suggested_direction": "maximize",
                "reason": "Transition name suggests accepted or passed quality output."
            })

        elif role == "candidate_quality_fail_transition":
            model_interface["candidate_kpis"].append({
                "name": f"count_{transition['name']}",
                "source_type": "transition",
                "source": transition["name"],
                "suggested_aggregation": "event_count",
                "suggested_direction": "minimize",
                "reason": "Transition name suggests failed quality, rejection, defect, or scrap."
            })

        elif role == "candidate_arrival_transition":
            model_interface["candidate_kpis"].append({
                "name": f"count_{transition['name']}",
                "source_type": "transition",
                "source": transition["name"],
                "suggested_aggregation": "event_count",
                "suggested_direction": "context-dependent",
                "reason": "Transition name suggests arrivals or demand entering the system."
            })

        elif role == "candidate_failure_transition":
            model_interface["candidate_kpis"].append({
                "name": f"count_{transition['name']}",
                "source_type": "transition",
                "source": transition["name"],
                "suggested_aggregation": "event_count",
                "suggested_direction": "minimize",
                "reason": "Transition name suggests machine failure or breakdown."
            })

        elif role == "candidate_repair_transition":
            model_interface["candidate_kpis"].append({
                "name": f"count_{transition['name']}",
                "source_type": "transition",
                "source": transition["name"],
                "suggested_aggregation": "event_count",
                "suggested_direction": "context-dependent",
                "reason": "Transition name suggests a repair action or repair completion."
            })

        elif role == "candidate_maintenance_transition":
            model_interface["candidate_kpis"].append({
                "name": f"count_{transition['name']}",
                "source_type": "transition",
                "source": transition["name"],
                "suggested_aggregation": "event_count",
                "suggested_direction": "context-dependent",
                "reason": "Transition name suggests maintenance or preventive maintenance."
            })

        # Timed transitions with distributions are exposed as stochastic parameters.
        distribution = transition.get("distribution")

        if (
            distribution is not None
            and transition.get("type") == "T"
            and distribution.get("type") != "weight"
        ):
            model_interface["stochastic_parameters"].append({
                "name": transition["name"],
                "source_type": "transition",
                "transition_type": transition["type"],
                "distribution": distribution
            })

            model_interface["candidate_decision_variables"].append({
                "name": f"parameter_of_{transition['name']}",
                "source_type": "transition",
                "source": transition["name"],
                "variable_type": "stochastic_parameter",
                "current_distribution": distribution,
                "reason": "Timed transition has a stochastic distribution that can be varied in scenario experiments."
            })

    # Warnings

    if not model_interface["candidate_kpis"]:
        model_interface["warnings"].append(
            "No candidate KPIs were detected. The decision-maker must define KPIs manually."
        )

    if not model_interface["candidate_decision_variables"]:
        model_interface["warnings"].append(
            "No candidate decision variables were detected. The decision-maker must define alternatives manually."
        )

    return model_interface


# Decision schema generator: Γ -> I_req

def generate_decision_input_requirements(model_interface):
    schema = {
        "decision_problem": {
            "name": None,
            "description": None,
            "goal": None,
            "objective_type": "weighted_kpi"
        },
        "kpis": [],
        "decision_variables": [],
        "constraints": [],
        "experiment_settings": {
            "horizon": None,
            "time_unit": "hours",
            "warm_up": 0,
            "replications": None,
            "confidence_level": 0.95,
            "seed_strategy": "common_random_numbers"
        },
        "evaluation": {
            "ranking_method": "weighted_score",
            "normalize_kpis": True
        },
        "warnings": model_interface.get("warnings", [])
    }

    for kpi in model_interface["candidate_kpis"]:
        schema["kpis"].append({
            "name": kpi["name"],
            "source": kpi["source"],
            "source_type": kpi["source_type"],
            "aggregation": kpi["suggested_aggregation"],
            "direction": kpi["suggested_direction"],
            "weight": None,
            "selected": None,
            "requires_confirmation": True,
            "reason": kpi["reason"]
        })

    for variable in model_interface["candidate_decision_variables"]:
        item = {
            "name": variable["name"],
            "source": variable["source"],
            "source_type": variable["source_type"],
            "variable_type": variable["variable_type"],
            "selected": None,
            "requires_confirmation": True,
            "reason": variable["reason"]
        }

        if variable["variable_type"] == "integer":
            item["suggested_values"] = variable.get("suggested_values", [])
            item["selected_values"] = None

        elif variable["variable_type"] == "stochastic_parameter":
            item["current_distribution"] = variable.get("current_distribution")
            item["alternative_values"] = None

        schema["decision_variables"].append(item)

    return schema


# Main pipeline

def run_pipeline(pnml_path, output_dir="output"):
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    spn_model, metadata = parse_pnml_to_spn_and_metadata(pnml_path)

    model_interface = extract_model_interface(metadata)

    decision_schema = generate_decision_input_requirements(model_interface)

    validation_report = validate_supported_pnml_spn_profile(
        metadata=metadata,
        model_interface=model_interface
    )

    metadata_path = output_dir / "model_metadata.json"
    interface_path = output_dir / "model_interface.json"
    schema_path = output_dir / "decision_input_requirements.json"
    validation_path = output_dir / "pnml_profile_validation.json"

    with open(metadata_path, "w", encoding="utf-8") as f:
        json.dump(metadata, f, indent=2)

    with open(interface_path, "w", encoding="utf-8") as f:
        json.dump(model_interface, f, indent=2)

    with open(schema_path, "w", encoding="utf-8") as f:
        json.dump(decision_schema, f, indent=2)

    with open(validation_path, "w", encoding="utf-8") as f:
        json.dump(validation_report, f, indent=2)

    print("\nGenerated files:")
    print(f"  - {metadata_path}")
    print(f"  - {interface_path}")
    print(f"  - {schema_path}")
    print(f"  - {validation_path}")

    return spn_model, metadata, model_interface, decision_schema, validation_report


if __name__ == "__main__":
    PNML_FILE = "examples/case_study_model.pnml"
    run_pipeline(PNML_FILE)
