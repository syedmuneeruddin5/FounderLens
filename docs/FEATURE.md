# Stage 3 — Synthesis & Review: Implementation Plan

> Status: **Awaiting approval**  
> Files touched: `src/synthesis_engine.py` (NEW), `src/ui/synthesis.py` (NEW), `src/prompts.py` (MODIFY — 2 new constants), `src/main.py` (MODIFY — wire routing), `tests/test_synthesis_stage.py` (MODIFY — full test harness)

---

## What This Stage Does

After Stage 2 exits, `canvas["stage"]` is `"synthesis"` and stays `"synthesis"` for the entire duration of Stage 3. Stage transitions to new canvas stage values (`"review"`, `"complete"`) are **not used**. Instead, a `st.session_state.synthesis_phase` sub-state drives what renders inside the single synthesis branch in `main.py`.

**Sub-state lifecycle:**

| `synthesis_phase` | What renders |
|---|---|
| `"loading"` | Spinner + synthesis LLM call runs. On success → `"cards"`. On failure → `st.error`, stays `"loading"` so user can retry. |
| `"cards"` | 7 review cards, each with Edit/Save/Cancel flow. |
| `"done"` | `canvas["stage"] = "complete"` is set and `st.rerun()` is called immediately — transitions to Stage 4. |

**Flow:**
1. `synthesis_phase` is initialized to `"loading"` inside `render_synthesis()` if not already present.
2. **One authoritative LLM call** reads the full `conversation_history`, overwrites all canvas fields, generates 7 narrative paragraphs into `canvas["synthesis"]`. Phase → `"cards"`.
3. **7 cards** render from `canvas["synthesis"]`. Each card has an **Edit** button. Founder types a correction; one targeted LLM call updates that card's paragraph **and** its underlying structured fields.
4. Founder clicks **"Looks good — generate my artifacts"** → `synthesis_phase = "done"` → `canvas["stage"] = "complete"` → `st.rerun()` exits to Stage 4.

---

## Open Questions (Clarified Before Coding)

Before writing a line, here are the design questions I resolved from the PRD + codebase review:

| # | Question | Resolution |
|---|---|---|
| Q1 | The `canvas.json` test file has no `synthesis` key at the top level. Should it? | Yes — `canvas["synthesis"]` must exist as a dict with 7 `None` values in the initialized canvas. The test file predates this. The test script will inject the key if absent (no change to canvas schema). |
| Q2 | `main.py` currently calls `st.write(st.session_state.completed_clusters)` in the synthesis branch. Should this guard exist in the synthesis engine too? | No. `completed_clusters` is interview-layer UI state. The synthesis engine only reads `canvas["conversation_history"]` — it never touches `completed_clusters`. The stub in `main.py` is just a debug view; we replace it entirely. |
| Q3 | PRD says: synthesis runs immediately when stage = "synthesis" with no UI shown. But Streamlit reruns on every interaction. How do we prevent re-running synthesis on every rerun? | `st.session_state.synthesis_phase` acts as the guard. It is initialized to `"loading"` once (inside `if "synthesis_phase" not in st.session_state`). After the LLM call succeeds, it flips to `"cards"`. On subsequent reruns, `synthesis_phase == "cards"` so the LLM call is never reached again. |
| Q4 | PRD says synthesis call "simultaneously populates structured fields AND generates 7 narrative paragraphs." Should these be one LLM call or two? | **One call.** The prompt asks for both in a single JSON response. Splitting into two calls doubles cost and creates consistency risk (the narrative could drift from the fields if generated separately). |
| Q5 | The card correction (Edit) flow: does it update `canvas["synthesis"][card_key]` only, or also the underlying structured fields? | **Both.** PRD §Stage 3: "Returns an updated synthesis paragraph AND the updated structured field values for that card only." The CARD_CORRECTION prompt must return both. |
| Q6 | For the Edit flow, should the correction go through a full re-render or a targeted card update? | **Targeted.** Only the card being edited re-renders. The other 6 remain unchanged. This is achieved by storing `edit_mode` state per card in `st.session_state`. |
| Q7 | What happens if synthesis LLM call fails (invalid JSON, network error)? | Up to 2 retries. On all retries exhausted → `st.error(message)` only. `synthesis_phase` stays `"loading"`. No fallback card rendering — showing half-extracted draft data would be misleading. The user can refresh to retry. |
| Q8 | The `canvas.json` test data has `stage: "synthesis"` but **no** `synthesis` key. The synthesis engine will write to `canvas["synthesis"]`. Does `canvas` need to be pre-seeded with this key? | **Updated:** `canvas.json` and `main.py` canvas initializer are both updated directly to include the `synthesis` key with all 7 fields as `None`. No defensive `setdefault` needed — the schema is the source of truth. |
| Q9 | `call_llm` vs `call_llm_stream` — which for synthesis? | **`call_llm`** (non-streaming). The synthesis call produces structured JSON that must be parsed atomically. Streaming JSON is fragile. The card correction call also uses `call_llm`. Only the narrative-prose calls in Stage 4 (One-Pager) are candidates for streaming. |
| Q10 | The test script runs with `streamlit run tests/test_synthesis_stage.py`. But `synthesis_engine.py` lives in `src/`. How does the import path work? | The test script adds `src/` to `sys.path` before importing. Same pattern as running `streamlit run src/main.py` — Streamlit doesn't change the working directory. |

---

## Files to Create / Modify

### [NEW] `src/synthesis_engine.py`
### [NEW] `src/ui/synthesis.py`
### [MODIFY] `src/prompts.py` — add `SYNTHESIS` and `CARD_CORRECTION` constants
### [MODIFY] `src/main.py` — wire synthesis sub-state routing; add `synthesis` key to canvas initializer
### [MODIFY] `tests/test_data/canvas.json` — add `synthesis` key with 7 null fields
### [MODIFY] `tests/test_synthesis_stage.py` — full test harness

---

## 1. Prompt Engineering

### 1.1 `SYNTHESIS` Prompt

**Where used:** `synthesis_engine.py -> extract_canvas(canvas)`, called once from `main.py` when `stage == "synthesis"`.

**Temperature:** `0.2` — this is authoritative extraction, not creative generation. Low temperature minimizes hallucination.

**Why this design:**

The prompt is the most critical in the entire application (PRD 10). Its job is dual: extract structured JSON fields **and** write 7 narrative paragraphs — both in one call. The key constraints:

- **"Use null for absent — never invent."** If the founder didn't answer something, the field must stay `null`, not be inferred. This is enforced by repeating the rule in the system prompt, the user prompt, and the schema.
- **Narrative paragraphs must be grounded in what was said.** The paragraph for "The Problem" must reference specifics from the conversation (e.g., "boutique dress brands with 15–30% return rates") not generic startup-speak.
- **Fields should not be reframed optimistically.** The PRD explicitly states: "do not reframe into a more optimistic version."

**Prompt structure (SYSTEM + USER):**

```
SYSTEM:
You are a startup analyst extracting information from a founder interview.
Rules:
- Extract only what was explicitly stated. Do not infer, embellish, or reframe.
- Use null for any field where no clear signal was given. Never fabricate.
- Narrative paragraphs must be grounded in the founder's actual words.
- Do not reframe answers into a more optimistic version.
- Return valid JSON only — no markdown, no explanation.

USER:
Here is the full interview transcript:

{conversation_history_formatted}

Extract all fields from this interview into the schema below.
Also generate a narrative paragraph for each of the 7 synthesis sections.

Narrative paragraph rules:
- 2-4 sentences in the founder's voice
- Reference specific details from the interview (numbers, named tools, real examples)
- Must not add claims not discussed
- If evidence was weak, reflect that honestly

Return ONLY the JSON:
{canvas_schema_template}
```

**Why the schema is embedded in the prompt:**
The LLM must produce output that exactly mirrors the canvas structure. Embedding the schema as a JSON template (with `null` placeholders) serves as both instruction and output format guide — the model fills in the template rather than inventing a structure.

**The `synthesis` sub-schema returned inside the full canvas JSON:**
```json
{
  "synthesis": {
    "problem": "2-4 sentence narrative about the problem dimension",
    "audience": "2-4 sentence narrative about target audience",
    "market": "2-4 sentence narrative about market & timing",
    "solution": "2-4 sentence narrative about the solution",
    "competition": "2-4 sentence narrative about competition",
    "business_model": "2-4 sentence narrative about business model",
    "risks": "2-4 sentence narrative about risks and assumptions"
  }
}
```

---

### 1.2 `CARD_CORRECTION` Prompt

**Where used:** `synthesis_engine.py -> apply_card_correction(canvas, card_key, correction_text)`, called from `ui/synthesis.py` when a founder submits an edit.

**Temperature:** `0.3` — targeted correction, low temperature for precision.

**Why this design:**

The correction call is scoped to a **single card**. It must:
1. Interpret the founder's conversational correction
2. Update only the `synthesis` paragraph for that card
3. Update only the underlying structured fields relevant to that card (see card->fields mapping)
4. Touch **nothing else** in the canvas

**Prompt structure:**

```
SYSTEM:
You are updating a specific card in a startup canvas based on a founder's correction.
- Update ONLY the card named below. Touch no other fields.
- Reflect the correction faithfully — do not reframe or soften.
- If the correction contradicts a previous answer, use the new information.
- Return null for fields you cannot update from the correction.
- Return valid JSON only.

USER:
Card being updated: {card_name}

Current paragraph:
{current_paragraph}

Current underlying field values:
{current_fields_json}

Founder's correction:
{correction_text}

Return a JSON object with exactly two keys:
- "paragraph": updated narrative paragraph for this card (2-4 sentences)
- "fields": updated underlying field values using this schema (null for unchanged):
{card_schema}
```

**Why correction is scoped:** Allowing a correction to cascade across all cards would be unpredictable. The founder corrects one thing at a time.

---

## 2. `src/synthesis_engine.py` — Function Specifications

```python
def extract_canvas(canvas: dict) -> dict
```
- Reads `canvas["conversation_history"]`
- Builds the SYNTHESIS prompt (inserts conversation history + canvas schema template)
- Calls `call_llm(messages, json_mode=True, temperature=0.2)`
- Parses JSON response
- Merges all returned fields into canvas (overwrites draft values from Stage 2)
- Writes `canvas["synthesis"]` with the 7 narrative paragraphs
- Retries up to 2 times on JSON parse failure (appends JSON-fix instruction to messages on each retry)
- On permanent failure (all retries exhausted): raises `SynthesisError` with a human-readable message — does **not** return a partial canvas
- Returns the mutated canvas dict on success

```python
def apply_card_correction(canvas: dict, card_key: str, correction_text: str) -> dict
```
- `card_key` is one of: `"problem"`, `"audience"`, `"market"`, `"solution"`, `"competition"`, `"business_model"`, `"risks"`
- Reads current paragraph from `canvas["synthesis"][card_key]`
- Reads relevant underlying fields from canvas (using `_CARD_FIELD_MAP`)
- Builds the CARD_CORRECTION prompt
- Calls `call_llm(messages, json_mode=True, temperature=0.3)`
- Updates `canvas["synthesis"][card_key]` with new paragraph
- Merges returned `fields` dict into the relevant canvas field group(s)
- Returns the mutated canvas dict

**Internal `_CARD_FIELD_MAP`:**
```python
_CARD_FIELD_MAP = {
    "problem":        {"idea": ["problem", "why_now"], "audience": ["pain_description"]},
    "audience":       {"audience": ["primary_segment", "early_adopter_profile", "willingness_to_pay"]},
    "market":         {"market": ["size_bucket", "timing_signal", "tam_estimate"]},
    "solution":       {"solution": ["description", "key_differentiator", "ten_x_claim"]},
    "competition":    {"competition": ["alternatives", "differentiation", "unfair_advantage"]},
    "business_model": {"business_model": ["revenue_type", "who_pays", "price_bucket", "channels"]},
    "risks":          {},  # special case: full risks[] array handled separately
}
```

**Internal `_build_synthesis_messages(canvas)`:**
- Formats `conversation_history` as a readable Q&A transcript string (not raw JSON)
- Embeds the canvas schema template (all fields set to `null`)
- Returns `[{"role": "system", ...}, {"role": "user", ...}]`

**Internal `_merge_extracted_fields(canvas, extracted)`:**
- Overwrites all canvas field groups with extracted values (unlike Stage 2 `apply_extracted_signals` which only fills `None` gaps, this **always** overwrites — synthesis is authoritative)
- Handles `risks[]` separately — replaces the entire list

---

## 3. `src/ui/synthesis.py` — UI Specification

### Entry Point Functions

```python
def render_synthesis()
```
- Checks if `synthesis_phase` is in `st.session_state`; if not, initializes `st.session_state.synthesis_phase = "loading"`.
- Checks `st.session_state.synthesis_phase`:
  - If `"loading"`: shows spinner, calls `extract_canvas()`. On success → sets `synthesis_phase = "cards"` → `st.rerun()`. On `SynthesisError` → `st.error(str(e))`, phase stays `"loading"` (user can refresh to retry).
  - If `"cards"`: delegates to `render_review()` (defined below).
  - If `"done"`: sets `canvas["stage"] = "complete"` → `st.rerun()`.

```python
def render_review()
```
- Called internally by `render_synthesis()` when `synthesis_phase == "cards"`.
- Renders page header, 7 cards, and the exit CTA button.
- When CTA clicked: sets `synthesis_phase = "done"` → `st.rerun()`.

### Why Both Functions Are in `synthesis.py`

`render_synthesis()` is the single public entry point. It dispatches internally based on `synthesis_phase`. `render_review()` is a private helper called from within `render_synthesis()` — it is **not** exported or imported by `main.py`. `main.py` only needs `render_synthesis`.

---

### Stage 3 UI Layout and Components

**Overall feel:** Clean, document-like. 7 cards in a single column. Each card is visually distinct but part of a coherent whole. No sidebar. No tabs. Scrollable page.

**Header section (top of page):**
```
h2: "Here's what we heard."
p:  "Review each section below. If anything is off, hit Edit and tell us in plain English."
```

**7 Card Structure:**

Each card uses `st.container(border=True)` as its outer shell:

```
+-----------------------------------------------------+
|  LABEL (small caps, muted)        [Edit] button     |
|                                                     |
|  Narrative paragraph text                           |
|  (st.markdown — 2-4 sentences)                      |
|                                                     |
|  [if edit_mode is True for this card:]              |
|  st.text_area — "What should change?"               |
|  [Save changes]  [Cancel]  buttons                  |
+-----------------------------------------------------+
```

**Card labels (matching PRD):**
1. The Problem → `synthesis["problem"]`
2. Target Audience → `synthesis["audience"]`
3. Market & Timing → `synthesis["market"]`
4. Your Solution → `synthesis["solution"]`
5. Competition → `synthesis["competition"]`
6. Business Model → `synthesis["business_model"]`
7. Risks & Assumptions → `synthesis["risks"]`

**Streamlit components used per card:**
- `st.container(border=True)` — card shell
- `st.columns([5, 1])` — paragraph + Edit button side by side (col layout)
- `st.markdown(paragraph_text)` — the narrative display
- `st.button("Edit", key=f"edit_btn_{card_key}")` — toggle edit mode
- `st.text_area("What should change?", key=f"correction_{card_key}")` — correction input (only shown in edit mode)
- `st.button("Save changes", key=f"save_{card_key}", type="primary")` — submit correction
- `st.button("Cancel", key=f"cancel_{card_key}")` — discard edit
- `st.spinner("Updating...")` — wraps the correction LLM call

**Edit mode state (session_state, initialized once):**

```python
if "card_edit_mode" not in st.session_state:
    st.session_state.card_edit_mode = {k: False for k in CARD_ORDER}
```

When Edit clicked: `card_edit_mode[card_key] = True` → `st.rerun()`
When Cancel clicked: `card_edit_mode[card_key] = False` → `st.rerun()`
When Save clicked: call `apply_card_correction()` → `card_edit_mode[card_key] = False` → `st.rerun()`

**Null paragraph handling:**
If `canvas["synthesis"][card_key]` is `None`, show:
```
st.warning("We couldn't summarize this section. Click Edit to fill it in manually.")
```
Edit flow still works — founder types their own summary and it's saved as the paragraph.

**Bottom CTA (after all 7 cards):**
```python
st.divider()
if st.button("Looks good — generate my artifacts", type="primary", use_container_width=True):
    st.session_state.synthesis_phase = "done"
    st.rerun()
# Note: canvas["stage"] stays "synthesis" here. The "done" phase handler in
# render_synthesis() is what sets canvas["stage"] = "complete" and reruns.
```

**Synthesis loading state (`render_synthesis`):**
```python
with st.spinner("Synthesizing your interview..."):
    canvas = extract_canvas(canvas)
```
No intermediate progress — the call takes ~5–10 seconds. A single spinner is sufficient.

---

## 4. `src/main.py` — Changes Required

**Change 1 — Routing:** Replace the synthesis debug stub and the now-unused `"review"` branch. The `"review"` and `"complete"` branches in the original stub are removed/replaced:

```python
from ui.synthesis import render_synthesis

# ... existing imports (render_intake, render_interview) ...

elif st.session_state.canvas["stage"] == "synthesis":
    render_synthesis()
elif st.session_state.canvas["stage"] == "complete":
    st.write("Complete Stage")  # Stage 4 placeholder
```

> The `"review"` branch is **removed** from `main.py` entirely — there is no `canvas["stage"] == "review"` in the routing table.

**Change 2 — Canvas initializer:** Add `synthesis` key directly to the canvas dict in `main.py`:

```python
"synthesis": {
    "problem": None,
    "audience": None,
    "market": None,
    "solution": None,
    "competition": None,
    "business_model": None,
    "risks": None
},
```

---

## 5. `tests/test_synthesis_stage.py` — Test Script Design

**Goal:** Run `streamlit run tests/test_synthesis_stage.py` and jump directly into Stage 3 with the canvas pre-loaded from `tests/test_data/canvas.json`. Skip Stages 1 and 2 entirely.

**How it works:**
1. Adds `src/` to `sys.path`
2. Loads `canvas.json` into `st.session_state.canvas` (canvas.json already has the `synthesis` key — no injection needed)
3. `canvas["stage"]` is already `"synthesis"` in the test file
4. Initializes `synthesis_phase = "loading"` — triggers the LLM call on first render
5. App proceeds: synthesis call → `synthesis_phase = "cards"` → cards render

**Script structure:**
```python
import sys, json
import streamlit as st

sys.path.insert(0, "src")
from ui.synthesis import render_synthesis

st.set_page_config(page_title="FounderLens — Synthesis Test", page_icon="src/assets/logo.svg")
st.logo("src/assets/logo.svg", size="large")

if "canvas" not in st.session_state:
    with open("tests/test_data/canvas.json", "r") as f:
        st.session_state.canvas = json.load(f)

stage = st.session_state.canvas["stage"]
if stage == "synthesis":
    render_synthesis()
elif stage == "complete":
    st.success("Canvas confirmed. Stage 4 would begin here.")
    # Assert-style check per Ponytail rules:
    synth = st.session_state.canvas.get("synthesis", {})
    assert all(v is not None for v in synth.values()), "Synthesis produced null paragraphs"
    st.json(st.session_state.canvas)
```

**Run command:**
```bash
streamlit run tests/test_synthesis_stage.py
```

---

## 6. Edge Cases & Error Handling

| Scenario | Handling |
|---|---|
| Synthesis JSON parse failure (attempt 1 or 2) | Retry with "return valid JSON only" message appended to conversation |
| Synthesis JSON parse failure (all retries exhausted) | `SynthesisError` raised → caught in `render_synthesis()` → `st.error(message)`. `synthesis_phase` stays `"loading"`. User refreshes to retry. No cards rendered. |
| Card paragraph is `None` (shouldn't occur post-success, but defensive) | `st.warning("We couldn't summarize this section. Click Edit to fill it in.")` |
| Correction text is empty | `st.warning("Please describe what needs to change.")` — do not call LLM |
| Correction LLM call fails | `st.error(...)` — card reverts; no canvas mutation |
| `conversation_history` is empty | `extract_canvas()` raises `ValueError`; shown as `st.error` in `render_synthesis()` |

---

## 7. What Is NOT in Scope

- Stage 4 (artifact generation) — `main.py` still shows placeholder
- Changes to `interview_engine.py` or `ui/interview.py`
- New CSS files — styling stays consistent with existing `intake.py` / `interview.py` patterns

---

## 8. Verification Plan

1. `streamlit run tests/test_synthesis_stage.py` — synthesis call fires, `synthesis_phase` flips to `"cards"`, all 7 cards render with non-null paragraphs
2. Click Edit on one card → text area appears; other cards unaffected
3. Type a correction → Save → card re-renders with updated paragraph, `synthesis_phase` stays `"cards"`
4. Click "Looks good — generate my artifacts" → `synthesis_phase = "done"` → `canvas["stage"] = "complete"` → assert fires cleanly
5. Inspect `st.session_state.canvas["synthesis"]` — all 7 paragraphs non-null
6. Inspect relevant canvas fields for the corrected card — verify they were updated
