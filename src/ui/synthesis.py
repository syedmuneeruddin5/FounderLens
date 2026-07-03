import streamlit as st
from synthesis_engine import extract_canvas, apply_card_correction, SynthesisError

CARD_ORDER = [
    "problem", "audience", "market", "solution",
    "competition", "business_model", "risks"
]

CARD_LABELS = {
    "problem": "The Problem",
    "audience": "Target Audience",
    "market": "Market & Timing",
    "solution": "Your Solution",
    "competition": "Competition",
    "business_model": "Business Model",
    "risks": "Risks & Assumptions"
}

# Curated accent colors per card — muted, brand-friendly
CARD_COLORS = {
    "problem":        "#E53E3E",  # rose
    "audience":       "#4F46E5",  # indigo
    "market":         "#0891B2",  # sky/teal
    "solution":       "#059669",  # emerald
    "competition":    "#D97706",  # amber
    "business_model": "#7C3AED",  # violet
    "risks":          "#EA580C",  # orange
}


def _label_badge(card_key: str) -> str:
    color = CARD_COLORS[card_key]
    label = CARD_LABELS[card_key].upper()
    return (
        f'<span style="background:color-mix(in srgb, {color} 30%, transparent);color:#fff;'
        f'padding:5px 10px;border-radius:4px;'
        f'font-size:11px;font-weight:600;letter-spacing:0.05em;">'
        f'{label}</span>'
    )


def render_synthesis():
    if "synthesis_phase" not in st.session_state:
        st.session_state.synthesis_phase = "loading"

    phase = st.session_state.synthesis_phase

    if phase == "loading":
        with st.spinner("Synthesizing your interview..."):
            try:
                st.session_state.canvas = extract_canvas(st.session_state.canvas)
                st.session_state.synthesis_phase = "cards"
                st.rerun()
            except SynthesisError as e:
                st.error(str(e))
    elif phase == "cards":
        _render_review()
    elif phase == "done":
        st.session_state.canvas["stage"] = "artifacts"
        st.rerun()


def _render_review():
    # Inject CSS for the Edit button to reduce height/font-size and add horizontal padding
    st.html("""
    <style>
    /* Target only Edit buttons using their key-based class prefix */
    div[class*="st-key-edit_btn_"] button {
        padding: 0px 15px !important; /* Increased horizontal padding, minimal vertical */
        min-height: 26px !important;
        height: 26px !important;
        border-radius: 4px !important;
    }
    div[class*="st-key-edit_btn_"] button p {
        font-size: 13px !important;
    }
    </style>
    """)

    st.header("Let's make sure we have your story straight.")
    st.markdown("Review each section below. If anything is off, hit **Edit** and tell us in plain English.")

    if "card_edit_mode" not in st.session_state:
        st.session_state.card_edit_mode = {k: False for k in CARD_ORDER}

    canvas = st.session_state.canvas
    synthesis = canvas.get("synthesis", {})

    for card_key in CARD_ORDER:
        edit_mode = st.session_state.card_edit_mode.get(card_key, False)

        with st.container(border=True):
            # Header row: colored badge label + tight Edit button
            col_label, col_btn = st.columns([9, 1], vertical_alignment="center")

            with col_label:
                st.markdown(_label_badge(card_key), unsafe_allow_html=True)

            with col_btn:
                if not edit_mode:
                    if st.button("Edit", key=f"edit_btn_{card_key}"):
                        st.session_state.card_edit_mode[card_key] = True
                        st.rerun()

            # Paragraph body
            paragraph = synthesis.get(card_key)
            if paragraph is None:
                st.warning("We couldn't summarize this section. Click Edit to add a correction.")
            else:
                st.text(paragraph)

            # Edit mode: text input + right-aligned Apply / Cancel
            if edit_mode:
                correction = st.text_input(
                    "Your correction",
                    key=f"correction_{card_key}",
                    placeholder="Type what you'd like to change..."
                )

                # Spacer + Cancel + Apply — tucked to the right
                with st.container(horizontal=True, horizontal_alignment="right", gap="xsmall"):

                    if st.button("Cancel", key=f"cancel_{card_key}"):
                        st.session_state.card_edit_mode[card_key] = False
                        st.rerun()

                    if st.button("Apply", key=f"save_{card_key}", type="primary"):
                        if not correction.strip():
                            st.warning("Please describe what needs to change.")
                        else:
                            with st.spinner("Updating..."):
                                try:
                                    st.session_state.canvas = apply_card_correction(
                                        st.session_state.canvas, card_key, correction
                                    )
                                    st.session_state.card_edit_mode[card_key] = False
                                    st.rerun()
                                except SynthesisError as e:
                                    st.error(str(e))

    # CTA — centered, compact, not full-width
    # st.divider()
    st.markdown(
        "<p style='text-align:center;color:#6B7280;margin-top:14px;margin-bottom:10px;font-size:14px;'>"
        "Happy with everything above? You're ready for the next step."
        "</p>",
        unsafe_allow_html=True
    )
    col_l, col_cta, col_r = st.columns([2, 3, 2])
    with col_cta:
        if st.button("Generate My Artifacts →", type="primary", use_container_width=True):
            st.session_state.synthesis_phase = "done"
            st.rerun()
