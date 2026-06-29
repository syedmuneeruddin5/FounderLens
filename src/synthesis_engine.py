import json
from llm_client import call_llm
from prompts import SYNTHESIS_SYSTEM, SYNTHESIS_USER, CARD_CORRECTION_SYSTEM, CARD_CORRECTION_USER

class SynthesisError(Exception):
    pass

_CARD_GROUPS = {
    "problem": ["idea", "audience"],
    "audience": ["audience"],
    "market": ["market"],
    "solution": ["solution"],
    "competition": ["competition"],
    "business_model": ["business_model"],
    "risks": ["founder", "risks"]
}

def _generate_schema_template(canvas: dict, groups=None) -> dict:
    template = {}
    exclude = {"raw_input", "one_liner"}
    all_groups = groups or ["idea", "audience", "market", "solution", "competition", "business_model", "founder", "risks"]
    
    for g in all_groups:
        if g == "risks":
            template["risks"] = [{"assumption": None, "risk_level": None, "validation_method": None, "is_riskiest": None}]
        elif g in canvas and isinstance(canvas[g], dict):
            template[g] = {k: None for k in canvas[g] if k not in exclude}
            
    if not groups and "synthesis" in canvas and isinstance(canvas["synthesis"], dict):
        template["synthesis"] = {k: None for k in canvas["synthesis"]}
        
    return template

def _build_synthesis_messages(canvas: dict) -> list[dict]:
    history = canvas.get("conversation_history", [])
    if not history:
        raise ValueError("No conversation history to synthesize from.")
        
    formatted_history = ""
    for msg in history:
        formatted_history += f"Mentor: {msg.get('question', '')}\n"
        formatted_history += f"Founder: {msg.get('answer', '')}\n\n"
        
    user_prompt = SYNTHESIS_USER.format(
        conversation_history_formatted=formatted_history.strip(),
        canvas_schema_template=json.dumps(_generate_schema_template(canvas), indent=2)
    )
    
    return [
        {"role": "system", "content": SYNTHESIS_SYSTEM},
        {"role": "user", "content": user_prompt}
    ]

def _merge_extracted_fields(canvas: dict, extracted: dict) -> None:
    for k, v in extracted.items():
        if isinstance(v, dict):
            if k not in canvas:
                canvas[k] = {}
            for sub_k, sub_v in v.items():
                canvas[k][sub_k] = sub_v
        elif isinstance(v, list) and k == "risks":
            canvas[k] = v

def extract_canvas(canvas: dict) -> dict:
    messages = _build_synthesis_messages(canvas)
    
    for attempt in range(3):
        try:
            response = call_llm(messages, json_mode=True, temperature=0.3, max_tokens=4096)
            if not response:
                raise SynthesisError("LLM returned empty response")
            
            extracted = json.loads(response)
            _merge_extracted_fields(canvas, extracted)
            return canvas
            
        except json.JSONDecodeError:
            if attempt < 2:
                messages.append({"role": "user", "content": "You returned invalid JSON. Please return valid JSON only."})
            else:
                raise SynthesisError("Failed to parse synthesis response after multiple retries.")
        except Exception as e:
            if attempt < 2:
                continue
            raise SynthesisError(f"Synthesis extraction failed: {str(e)}")
            
    return canvas # Should not reach here

def apply_card_correction(canvas: dict, card_key: str, correction_text: str) -> dict:
    current_paragraph = canvas.get("synthesis", {}).get(card_key, "")
    
    groups = _CARD_GROUPS.get(card_key, [])
    current_fields = {g: canvas.get(g) for g in groups}
    schema_template = _generate_schema_template(canvas, groups=groups)

    user_prompt = CARD_CORRECTION_USER.format(
        card_name=card_key.replace("_", " ").title(),
        current_paragraph=current_paragraph,
        current_fields_json=json.dumps(current_fields, indent=2),
        correction_text=correction_text,
        card_schema=json.dumps(schema_template, indent=2)
    )
    
    messages = [
        {"role": "system", "content": CARD_CORRECTION_SYSTEM},
        {"role": "user", "content": user_prompt}
    ]
    
    response = call_llm(messages, json_mode=True, temperature=0.3)
    if not response:
        raise SynthesisError("LLM returned empty response during card correction.")
        
    try:
        updated_data = json.loads(response)
        
        # Update paragraph
        if "paragraph" in updated_data and updated_data["paragraph"] is not None:
            if "synthesis" not in canvas:
                canvas["synthesis"] = {}
            canvas["synthesis"][card_key] = updated_data["paragraph"]
            
        # Update fields
        if "fields" in updated_data and isinstance(updated_data["fields"], dict):
            if card_key == "risks" and "risks" in updated_data["fields"]:
                canvas["risks"] = updated_data["fields"]["risks"]
            else:
                for group, fields in updated_data["fields"].items():
                    if group in canvas and isinstance(canvas[group], dict) and isinstance(fields, dict):
                        for k, v in fields.items():
                            if v is not None:  # Null means unchanged as per prompt
                                canvas[group][k] = v
                                
        return canvas
        
    except json.JSONDecodeError:
        raise SynthesisError("Failed to parse card correction JSON response.")
