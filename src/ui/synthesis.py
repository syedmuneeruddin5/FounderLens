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
                # Stays in "loading", user can refresh/retry
    elif phase == "cards":
        _render_review()
    elif phase == "done":
        st.session_state.canvas["stage"] = "complete"
        st.rerun()

def _render_review():
    st.header("Here's what we heard.")
    st.markdown("Review each section below. If anything is off, hit Edit and tell us in plain English.")
    
    if "card_edit_mode" not in st.session_state:
        st.session_state.card_edit_mode = {k: False for k in CARD_ORDER}
        
    canvas = st.session_state.canvas
    synthesis = canvas.get("synthesis", {})
    
    for card_key in CARD_ORDER:
        with st.container(border=True):
            col1, col2 = st.columns([5, 1])
            
            with col1:
                st.markdown(f"**<small>{CARD_LABELS[card_key].upper()}</small>**", unsafe_allow_html=True)
            
            edit_mode = st.session_state.card_edit_mode.get(card_key, False)
            
            with col2:
                if not edit_mode:
                    if st.button("✏️ Edit", key=f"edit_btn_{card_key}"):
                        st.session_state.card_edit_mode[card_key] = True
                        st.rerun()
                        
            paragraph = synthesis.get(card_key)
            
            # Always show the paragraph (read-only)
            if paragraph is None:
                st.warning("We couldn't summarize this section. Click Edit to add a correction.")
            else:
                st.markdown(paragraph)
                
            if edit_mode:
                correction = st.text_input(
                    "Your correction",
                    key=f"correction_{card_key}",
                    placeholder="e.g. I'm targeting medium companies, not startups"
                )
                
                col_save, col_cancel = st.columns([1, 1])
                with col_save:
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
                with col_cancel:
                    if st.button("Cancel", key=f"cancel_{card_key}"):
                        st.session_state.card_edit_mode[card_key] = False
                        st.rerun()
                        
    st.divider()
    if st.button("✅ Looks good — generate my artifacts", type="primary", use_container_width=True):
        st.session_state.synthesis_phase = "done"
        st.rerun()
