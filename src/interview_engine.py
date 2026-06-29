import json
from llm_client import call_llm
from prompts import (
    INTERVIEW_SYSTEM,
    GENERATE_CLUSTER_PROMPT,
    GENERATE_PROBE_CLUSTER_PROMPT,
    EVALUATE_CLUSTER_PROMPT,
    QUESTION_BANK,
)

# The authoritative mapping of dimension to the canvas fields it cares about.
# Used for generating prompt context and checking completion.
DIMENSION_MAPPING = {
    "problem_discovery":       {"idea": ["problem"], "audience": ["pain_description"]},
    "target_audience":         {"audience": ["primary_segment", "early_adopter_profile"]},
    "market_timing":           {"market": ["timing_signal", "size_bucket"]},
    "solution_pressure":       {"solution": ["description", "key_differentiator", "ten_x_claim"]},
    "competitive_reality":     {"competition": ["alternatives", "differentiation"]},
    "business_model":          {"business_model": ["revenue_type", "who_pays", "price_bucket"]},
    "founder_market_fit_risk": {"founder": ["background_relevance", "validation_done"], "risks": []},
}

DIMENSION_ORDER = list(DIMENSION_MAPPING.keys())


# ─── Internal Helpers ─────────────────────────────────────────────────────────

def _build_canvas_summary(canvas):
    summary = {k: v for k, v in canvas.items() if k != "conversation_history"}
    return json.dumps(summary, indent=2)

def _build_conversation_history_summary(canvas):
    return json.dumps(canvas.get("conversation_history", []), indent=2)

def _format_qa_pairs(cluster):
    pairs = [{"question": q["question"], "format": q["format"], "answer": a} for q, a in zip(cluster["questions"], cluster["answers"])]
    return json.dumps(pairs, indent=2)

def _build_prior_signals(canvas, dimension):
    groups = list(DIMENSION_MAPPING.get(dimension, {}).keys())
    signals = {g: canvas.get(g) for g in groups}
    return json.dumps(signals, indent=2)

def _build_dimension_exchanges(canvas, dimension):
    history = canvas.get("conversation_history", [])
    entries = [e for e in history if e["dimension"] == dimension]
    return json.dumps(entries, indent=2)

def _format_question_bank(dimension):
    return json.dumps(QUESTION_BANK.get(dimension, {}), indent=2)

def _format_dimensions_covered(canvas):
    return json.dumps(canvas.get("dimensions_covered", {}), indent=2)


def _is_dimension_satisfied(canvas, dimension):
    for group, fields in DIMENSION_MAPPING.get(dimension, {}).items():
        if group == "risks":
            if not canvas.get("risks"): return False
            continue
        for field in fields:
            value = canvas.get(group, {}).get(field)
            if value is None or value == "" or value == []:
                return False
    return True


def _validate_cluster(cluster):
    if not isinstance(cluster, dict):
        raise ValueError("Cluster is not a dict.")
    if not cluster.get("questions"):
        raise ValueError("questions array is empty — you must generate at least one question for this dimension.")
    for q in cluster.get("questions", []):
        if not q.get("question") or not q.get("format"):
            raise ValueError(f"Malformed question in cluster: {q}")
        # Replace any stray 'scale' format with 'multiple_choice' as a safety guard
        if q["format"] == "scale":
            q["format"] = "multiple_choice"
            # Inject fallback options so the next check doesn't crash
            if not q.get("options"):
                q["options"] = ["Low", "Medium", "High"]
        if q["format"] in ("multiple_choice", "multi_select") and not q.get("options"):
            raise ValueError(f"Question with format '{q['format']}' is missing options: {q['question']}")


def _finalize_cluster(cluster, dimension):
    cluster["dimension"] = dimension  # Always enforce — never trust the LLM alone
    cluster["answers"] = [None] * len(cluster["questions"])
    cluster["current_index"] = 0
    return cluster


def _call_llm_with_retry(messages, temperature, context_label):
    for attempt in range(2):
        raw = call_llm(messages, json_mode=True, temperature=temperature)
        try:
            cluster = json.loads(raw)
            _validate_cluster(cluster)
            return cluster
        except (json.JSONDecodeError, ValueError) as e:
            messages = list(messages) + [
                {"role": "assistant", "content": raw},
                {"role": "user", "content": f"Your response had a formatting error: {e}. Please fix it and return valid JSON only."},
            ]
            last_error = e
    raise ValueError(f"LLM failed to produce a valid cluster for '{context_label}' after 2 attempts. Last error: {last_error}")


def _build_messages(canvas, user_content):
    system = INTERVIEW_SYSTEM.format(
        raw_input=canvas.get("idea", {}).get("raw_input", ""),
        canvas_summary=_build_canvas_summary(canvas),
    )
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": user_content},
    ]


# ─── Public Functions ─────────────────────────────────────────────────────────

def get_next_dimension(canvas):
    covered = canvas.setdefault("dimensions_covered", {})
    for dim in DIMENSION_ORDER:
        if not covered.get(dim, False):
            return dim
    return None


def is_complete(canvas):
    return all(canvas.get("dimensions_covered", {}).values())


def generate_cluster(canvas):
    dimension = get_next_dimension(canvas)
    if dimension is None:
        raise ValueError("All dimensions are already covered.")

    user_content = GENERATE_CLUSTER_PROMPT.format(
        dimension=dimension,
        is_probe=False,
        dimensions_covered=_format_dimensions_covered(canvas),
        conversation_history_summary=_build_conversation_history_summary(canvas),
        question_bank=_format_question_bank(dimension),
        probe_context="",
    )
    messages = _build_messages(canvas, user_content)
    cluster = _call_llm_with_retry(messages, temperature=0.7, context_label=dimension)



    res = _finalize_cluster(cluster, dimension)
    print(f"\n--- Dimension: {dimension} ---")
    for i, q in enumerate(res["questions"], 1):
        q_type = q.get("format")
        opts = f" (Options: {', '.join(q['options'])})" if q.get("options") else ""
        print(f"  Q: {q['question']}{opts} [Type: {q_type}]")
    return res



def generate_probe_cluster(canvas, dimension, probe_reason):
    user_content = GENERATE_PROBE_CLUSTER_PROMPT.format(
        dimension=dimension,
        probe_reason=probe_reason,
        dimension_exchanges=_build_dimension_exchanges(canvas, dimension),
    )
    messages = _build_messages(canvas, user_content)
    cluster = _call_llm_with_retry(messages, temperature=0.7, context_label=f"{dimension} probe")

    if not cluster.get("questions"):
        # Probe returned nothing — treat dimension as covered and move on
        canvas.setdefault("dimensions_covered", {})[dimension] = True
        return None

    cluster["is_probe"] = True
    return _finalize_cluster(cluster, dimension)


def evaluate_cluster(canvas, cluster):
    user_content = EVALUATE_CLUSTER_PROMPT.format(
        dimension=cluster["dimension"],
        qa_pairs=_format_qa_pairs(cluster),
        prior_signals=_build_prior_signals(canvas, cluster["dimension"]),
    )
    messages = _build_messages(canvas, user_content)
    raw = call_llm(messages, json_mode=True, temperature=0.3)
    result = json.loads(raw)

    if "covered" not in result or "extracted_signals" not in result:
        raise ValueError("Evaluation response is missing required fields.")

    # Update dimensions_covered directly — do not delegate this to the UI layer
    canvas.setdefault("dimensions_covered", {})[cluster["dimension"]] = result.get("covered", False)

    # Side effect: merge signals into canvas draft fields
    apply_extracted_signals(canvas, result.get("extracted_signals", {}))
    return result


def apply_extracted_signals(canvas, signals):
    if not signals:
        return

    # Scalar field groups
    scalar_groups = ["idea", "audience", "market", "solution", "competition", "business_model", "founder"]
    for group in scalar_groups:
        group_signals = signals.get(group)
        if not isinstance(group_signals, dict):
            continue
        canvas_group = canvas.setdefault(group, {})
        for field, value in group_signals.items():
            if value is None:
                continue
            existing = canvas_group.get(field)
            # For list fields: extend without duplicates
            if isinstance(existing, list):
                if isinstance(value, list):
                    for item in value:
                        if item not in existing:
                            existing.append(item)
            else:
                # Only write if field is currently empty
                if existing is None:
                    canvas_group[field] = value

    # risks[] — append new entries, deduplicating by assumption text
    risk_signals = signals.get("risks")
    if isinstance(risk_signals, list):
        canvas_risks = canvas.setdefault("risks", [])
        existing_assumptions = {r["assumption"] for r in canvas_risks if r.get("assumption")}
        for risk in risk_signals:
            if risk.get("assumption") and risk["assumption"] not in existing_assumptions:
                canvas_risks.append(risk)
                existing_assumptions.add(risk["assumption"])
