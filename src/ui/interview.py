import streamlit as st
from interview_engine import (
    generate_cluster,
    generate_probe_cluster,
    evaluate_cluster,
    is_complete,
)
from llm_client import RateLimitExceededError

def _render_question_header(question, question_number=None):
    # Renders the mentor-style question card header common to all input types
    
    # Subtle question counter badge (no dimension labels — UX spec: feels like a mentor, not a rubric)
    if question_number is not None:
        st.markdown(
            f'<p style="font-size: 0.78rem; font-weight: 600; letter-spacing: 0.12em; '
            f'color: var(--text-color, #888); text-transform: uppercase; margin-bottom: 0.25rem;">'
            f'Question {question_number}</p>', unsafe_allow_html=True )
    
    # The actual question — large, readable, prominent
    st.markdown(
        f'<h3 style=" letter-spacing: 0.6px; '
        f'margin-top: 0;">{question}</h2>',
        unsafe_allow_html=True,
    )


def _render_submit_button(label="Submit Answer"):
    st.write("")
    return st.button(label, type="primary", use_container_width=True)


def render_open_text( question, key, placeholder="Share your thoughts here...", question_number=None, helper_text=None):
    # Renders a narrative open-text question panel
    # Used for: evidence-based, nuanced, or narrative answers where a bounded
    # option set would constrain the founder's thinking.
    
    with st.container(gap='xsmall'):
        _render_question_header(question, question_number)

        # Hint text (Mom Test framing cue, shown lightly)
        if helper_text:
            st.caption(helper_text)

    answer = st.text_area( label="Your answer", key=key, placeholder=placeholder, height=160, label_visibility="collapsed")

    submitted = _render_submit_button()

    if submitted:
        if not answer or not answer.strip():
            st.warning("Please share your thoughts before continuing.")
            return None
        return answer.strip()

    return None


# ─────────────────────────────────────────────
# INPUT TYPE 2: multiple_choice
# ─────────────────────────────────────────────

def render_multiple_choice(question, options, key, question_number=None, helper_text=None):
    _render_question_header(question, question_number)
    if helper_text:
        st.caption(helper_text)

    selection = st.radio(
        label="Select one",
        options=options,
        key=f"{key}_radio",
        label_visibility="collapsed"
    )

    other_val = ""
    if selection == "Other":
        other_val = st.text_input(
            label="Please specify:",
            key=f"{key}_other_input",
            placeholder="Please specify..."
        )

    submitted = _render_submit_button()
    if submitted:
        if selection is None:
            st.warning("Please select one of the options above.")
            return None
        if selection == "Other":
            if not other_val or not other_val.strip():
                st.warning("Please specify your answer for 'Other'.")
                return None
            return f"Other: {other_val.strip()}"
        return selection
    return None


# ─────────────────────────────────────────────
# INPUT TYPE 3: multi_select
# ─────────────────────────────────────────────

def render_multi_select(question, options, key, question_number=None, helper_text=None):
    # Renders a multi-select question panel using st.pills (multi mode).
    # Returns a list of selected strings, or None if nothing is selected.
    # Requires Streamlit >= 1.32. Falls back to st.multiselect if unavailable.
    _render_question_header(question, question_number)

    if helper_text:
        st.caption(helper_text)

    try:
        selected = st.pills(
            label="Select all that apply",
            options=options,
            selection_mode="multi",
            key=key,
            label_visibility="collapsed",
        )
    except TypeError:
        # Fallback: older Streamlit without selection_mode="multi"
        selected = st.multiselect(
            label="Select all that apply",
            options=options,
            key=key,
            label_visibility="collapsed",
        )

    other_val = ""
    if selected and "Other" in selected:
        other_val = st.text_input(
            label="Please specify for 'Other':",
            key=f"{key}_other_input",
            placeholder="Please specify..."
        )

    submitted = _render_submit_button()

    if submitted:
        if not selected:
            st.warning("Please select at least one option.")
            return None
        if "Other" in selected:
            if not other_val or not other_val.strip():
                st.warning("Please specify your answer for 'Other'.")
                return None
            processed_selected = [
                f"Other: {other_val.strip()}" if opt == "Other" else opt
                for opt in selected
            ]
            return processed_selected
        return selected

    return None

def render_yes_no( question, key, question_number=None, helper_text=None, yes_label="Yes", no_label="No"):
    
    # Renders a binary yes/no question panel as two large choice buttons
    _render_question_header(question, question_number)

    if helper_text:
        st.caption(helper_text)

    st.markdown("<div style='margin-top: 0.5rem;'></div>", unsafe_allow_html=True)

    col_yes, col_no = st.columns(2, gap="medium")

    with col_yes:
        yes_clicked = st.button( yes_label, key=f"{key}_yes", type="primary", use_container_width=True)

    with col_no:
        no_clicked = st.button( no_label, key=f"{key}_no", type="secondary", use_container_width=True)

    if yes_clicked: return "yes"
    if no_clicked: return "no"

    return None


# ─── Dispatcher ───────────────────────────────────────────────────────────────

def _dispatch_question(question_dict, key, question_number):
    fmt = question_dict.get("format")
    q   = question_dict.get("question", "")

    if fmt == "open_text":
        return render_open_text(
            question=q,
            key=key,
            placeholder=question_dict.get("placeholder") or "Share your thoughts here...",
            question_number=question_number,
            helper_text=question_dict.get("helper_text"),
        )
    elif fmt == "multiple_choice":
        return render_multiple_choice(
            question=q,
            options=question_dict.get("options") or [],
            key=key,
            question_number=question_number,
            helper_text=question_dict.get("helper_text"),
        )
    elif fmt == "multi_select":
        return render_multi_select(
            question=q,
            options=question_dict.get("options") or [],
            key=key,
            question_number=question_number,
            helper_text=question_dict.get("helper_text"),
        )
    elif fmt == "yes_no":
        return render_yes_no(
            question=q,
            key=key,
            question_number=question_number,
            helper_text=question_dict.get("helper_text"),
            yes_label=question_dict.get("yes_label") or "Yes",
            no_label=question_dict.get("no_label") or "No",
        )
    else:
        # Safety guard: if AI returns 'scale' despite prompt, treat as multiple_choice
        if fmt == "scale":
            return render_multiple_choice(
                question=q,
                options=question_dict.get("options") or [],
                key=key,
                question_number=question_number,
                helper_text=question_dict.get("helper_text"),
            )
        st.error(f"Unknown question format: {fmt}")
        return None


# ─── Main Entry Point ─────────────────────────────────────────────────────────

def render_interview():
    canvas = st.session_state.canvas

    # Initialize interview-local state on first entry
    if "current_cluster" not in st.session_state:
        st.session_state.current_cluster = None
        st.session_state.completed_clusters = []
        st.session_state.interview_ready = False

    # Generate first cluster if none exists yet
    if st.session_state.current_cluster is None:
        with st.spinner("Preparing your first question..."):
            try:
                cluster = generate_cluster(canvas)
            except RateLimitExceededError as e:
                st.error(str(e))
                return
            except Exception as e:
                st.error(f"Couldn't generate the first question. Please refresh and try again.\n\n_{e}_")
                return
        st.session_state.current_cluster = cluster
        st.session_state.interview_ready = True
        st.rerun()

    cluster = st.session_state.current_cluster
    idx = cluster["current_index"]

    # Global question counter — computed from completed clusters + progress in current
    total_answered = sum(
        len(c["answers"]) for c in st.session_state.completed_clusters
    ) + idx
    question_number = total_answered + 1

    question_dict = cluster["questions"][idx]

    # Key is globally unique: dimension + position + how many clusters are done
    key = f"q_{cluster['dimension']}_{idx}_{len(st.session_state.completed_clusters)}"

    answer = _dispatch_question(question_dict, key, question_number)

    if answer is None:
        return

    # Store answer and advance index
    cluster["answers"][idx] = answer
    cluster["current_index"] += 1

    # More questions remain in this cluster — show next
    if cluster["current_index"] < len(cluster["questions"]):
        st.rerun()
        return

    # All cluster questions answered — evaluate
    with st.spinner("Thinking about your answers..."):
        try:
            result = evaluate_cluster(canvas, cluster)
        except RateLimitExceededError as e:
            st.error(str(e))
            return
        except Exception as e:
            st.error(f"Something went wrong evaluating your answers. Please refresh and try again.\n\n_{e}_")
            return

    # Append all Q&A to conversation_history
    # multi_select answers are lists — join to flat string for history consistency
    for i, q in enumerate(cluster["questions"]):
        raw_answer = cluster["answers"][i]
        answer_str = ", ".join(raw_answer) if isinstance(raw_answer, list) else raw_answer
        canvas["conversation_history"].append({
            "dimension": cluster["dimension"],
            "question": q["question"],
            "question_format": q["format"],
            "answer": answer_str,
            "probe_triggered": cluster.get("is_probe", False),
        })

    # dimensions_covered is updated by evaluate_cluster inside the engine — no UI write needed

    # Archive this cluster
    st.session_state.completed_clusters.append(cluster)

    # ── Decide next step ──────────────────────────────────────────────────────

    if is_complete(canvas):
        canvas["stage"] = "synthesis"
        st.rerun()
        return

    # Only probe once per dimension — if this cluster was already a probe, move on
    if result.get("probe_needed") and not cluster.get("is_probe"):
        with st.spinner("Following up on something you mentioned..."):
            try:
                probe = generate_probe_cluster(
                    canvas,
                    result["dimension"],
                    result.get("probe_reason", ""),
                )
            except RateLimitExceededError as e:
                st.error(str(e))
                return
            except Exception as e:
                st.error(f"Couldn't generate the follow-up question. Please refresh and try again.\n\n_{e}_")
                return
        if probe is None:
            # Engine auto-covered the dimension (zero questions needed) — fall through to next
            pass
        else:
            st.session_state.current_cluster = probe
            st.rerun()
            return

    # Move to next dimension (loop in case generate_cluster auto-covers and returns None)
    with st.spinner("Moving to the next topic..."):
        next_cluster = None
        while next_cluster is None:
            if is_complete(canvas):
                canvas["stage"] = "synthesis"
                st.rerun()
                return
            try:
                next_cluster = generate_cluster(canvas)
            except RateLimitExceededError as e:
                st.error(str(e))
                return
            except Exception as e:
                st.error(f"Couldn't generate the next question. Please refresh and try again.\n\n_{e}_")
                return
    st.session_state.current_cluster = next_cluster
    st.rerun()