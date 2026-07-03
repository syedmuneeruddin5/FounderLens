import openai
from dotenv import load_dotenv
import os
import logging
import json
import re

class RateLimitExceededError(Exception):
    pass

def _handle_rate_limit(e):
    error_msg = str(e)
    wait_time_str = "a few minutes"
    match = re.search(r"Please try again in ([0-9mh\.s]+)", error_msg)
    if match:
        raw_time = match.group(1)
        m = re.search(r'(\d+)m', raw_time)
        s = re.search(r'([\d\.]+)s', raw_time)
        minutes = int(m.group(1)) if m else 0
        seconds = float(s.group(1)) if s else 0
        
        if minutes:
            minutes += 1 if seconds > 30 else 0
            wait_time_str = f"approx. {minutes} minute{'s' if minutes > 1 else ''}"
        else:
            sec = int(round(seconds))
            wait_time_str = f"approx. {sec} second{'s' if sec > 1 else ''}"
            
    raise RateLimitExceededError(f"Token rate limit exceeded. Please wait {wait_time_str} before trying again.")


load_dotenv()

# TEMP: Setup logger to log to file
logger = logging.getLogger("llm_client")
logger.setLevel(logging.INFO)
if not logger.handlers:
    # simple file handler (mode='w' clears previous logs on startup)
    handler = logging.FileHandler("logs/llm_calls.log", mode="w", encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s - %(levelname)s - %(message)s"))
    logger.addHandler(handler)

def _format_json(text):
    try:
        return json.dumps(json.loads(text), indent=2)
    except Exception:
        return text

def _get_client(provider="groq"):
    try:
        if provider == "groq":
            return openai.OpenAI(
                base_url="https://api.groq.com/openai/v1",
                api_key=os.getenv("GROQ_API_KEY"),
                max_retries=3
            )
        elif provider == "openrouter":
            return openai.OpenAI(
                base_url="https://openrouter.ai/api/v1",
                api_key=os.getenv("OPEN_ROUTER_API_KEY"),
            )
    except Exception as e:
        print("\033[91m" + f"Error initializing {provider} client: {e}" + "\033[0m")
        return None

def _execute_with_fallback(call_func, kwargs, primary_model, fallback_model="openrouter/free"):
    primary_error = None
    
    # Try primary (Groq)
    try:
        client = _get_client("groq")
        if client:
            return call_func(client, primary_model, **kwargs), "Groq"
    except Exception as e:
        print("\033[93m" + f"Primary LLM failed ({type(e).__name__}: {e}). Falling back to OpenRouter..." + "\033[0m")
        primary_error = e
        
    # Try fallback (OpenRouter)
    try:
        client = _get_client("openrouter")
        if client:
            return call_func(client, fallback_model, **kwargs), "OpenRouter"
    except openai.RateLimitError as e:
        _handle_rate_limit(e)
    except Exception as e:
        print("\033[91m" + f"Error calling fallback LLM: {e}" + "\033[0m")
        
    # If we got here, both failed
    if isinstance(primary_error, openai.RateLimitError):
        _handle_rate_limit(primary_error)
        
    return None, None

def call_llm(messages, json_mode=False, model="openai/gpt-oss-120b", temperature=None, max_tokens=None):
    # TEMP: Remove temporary logging later
    logger.info("LLM Input (call_llm):\n%s", json.dumps(messages, indent=2))
    
    kwargs = {
        "messages": messages,
        "response_format": {"type": "json_object"} if json_mode else None
    }
    if temperature is not None:
        kwargs["temperature"] = temperature
    if max_tokens is not None:
        kwargs["max_tokens"] = max_tokens
        
    def _do_call(client, req_model, **kw):
        return client.chat.completions.create(model=req_model, **kw)
        
    response, provider = _execute_with_fallback(_do_call, kwargs, primary_model=model)
    if response:
        content = response.choices[0].message.content
        # TEMP: Remove temporary logging later
        logger.info("LLM Output (call_llm) [%s]:\n%s", provider, _format_json(content))
        return content
    return None

def call_llm_stream(messages, json_mode=False, model="openai/gpt-oss-120b", temperature=None, max_tokens=None):
    # TEMP: Remove temporary logging later
    logger.info("LLM Input (call_llm_stream):\n%s", json.dumps(messages, indent=2))
    
    kwargs = {
        "messages": messages,
        "response_format": {"type": "json_object"} if json_mode else None,
        "stream": True
    }
    if temperature is not None:
        kwargs["temperature"] = temperature
    if max_tokens is not None:
        kwargs["max_tokens"] = max_tokens
        
    def _do_call(client, req_model, **kw):
        return client.chat.completions.create(model=req_model, **kw)
        
    response, provider = _execute_with_fallback(_do_call, kwargs, primary_model=model)
    if not response:
        return
    
    accumulated_content = []
    for chunk in response:
        if chunk.choices[0].delta.content:
            content = chunk.choices[0].delta.content
            accumulated_content.append(content)
            yield content
            
    full_output = "".join(accumulated_content)
    # TEMP: Remove temporary logging later
    logger.info("LLM Output (call_llm_stream) [%s]:\n%s", provider, _format_json(full_output))

# ENHANCE: Retry Mechanism, Rate Limiting