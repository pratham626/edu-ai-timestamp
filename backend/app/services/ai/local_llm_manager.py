import json
from pathlib import Path
import re
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse
import httpx
from app.core.exceptions import LocalOnlyPolicyError


ALLOWED_LOCAL_PROVIDERS = {"lm_studio", "llama_cpp", "rule_based"}
ALLOWED_LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}
DEFAULT_LOCAL_PRIORITY = ["lm_studio", "llama_cpp", "rule_based"]


def assert_local_only_provider(provider: str) -> None:
    """Enforce that only local inference providers are ever selected."""
    if provider not in ALLOWED_LOCAL_PROVIDERS:
        raise LocalOnlyPolicyError(
            f"Provider '{provider}' is not permitted. Only local providers are allowed: "
            f"{', '.join(sorted(ALLOWED_LOCAL_PROVIDERS))}."
        )


def assert_local_only_url(url: str) -> str:
    """Enforce that local LLM HTTP calls can ONLY target localhost/127.0.0.1."""
    cleaned = (url or "").strip().rstrip("/")
    if cleaned.lower().endswith("/v1"):
        cleaned = cleaned[:-3].rstrip("/")
    parsed = urlparse(cleaned)
    if parsed.scheme not in ("http", "https"):
        raise LocalOnlyPolicyError(f"Invalid local server URL scheme in '{url}'.")
    host = (parsed.hostname or "").lower()
    if host not in ALLOWED_LOCAL_HOSTS:
        raise LocalOnlyPolicyError(
            f"External host '{host}' is blocked by the 100% local-only AI policy. "
            "Only localhost (127.0.0.1 / localhost) endpoints are permitted."
        )
    return cleaned


def _extract_json_block(raw_text: str) -> Any:
    text = (raw_text or "").strip()
    # Strip Qwen3 <think>...</think> reasoning blocks if present
    text = re.sub(r"<think>[\s\S]*?</think>", "", text, flags=re.IGNORECASE).strip()
    if text.startswith("```"):
        lines = text.splitlines()[1:]
        if lines and lines[-1].strip().startswith("```"):
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    start_obj = text.find("{")
    end_obj = text.rfind("}")
    if start_obj != -1 and end_obj > start_obj:
        text = text[start_obj : end_obj + 1]
    return json.loads(text)


def check_lm_studio_status(base_url: str = "http://127.0.0.1:1234", timeout_sec: float = 0.6) -> Dict[str, Any]:
    """Probe local LM Studio OpenAI-compatible server (/v1/models)."""
    try:
        safe_url = assert_local_only_url(base_url)
    except LocalOnlyPolicyError as exc:
        return {"available": False, "url": base_url, "models": [], "error": exc.message}

    try:
        with httpx.Client(timeout=timeout_sec) as client:
            r = client.get(f"{safe_url}/v1/models")
            if r.status_code == 200:
                data = r.json()
                models = [m.get("id") for m in data.get("data", []) if m.get("id")]
                return {"available": True, "url": safe_url, "models": models}
    except Exception:
        pass
    return {"available": False, "url": safe_url, "models": []}


def check_llama_cpp_status(
    base_url: str = "http://127.0.0.1:8080",
    model_path: str = "",
    timeout_sec: float = 0.6,
) -> Dict[str, Any]:
    """Probe local llama.cpp server (/health or /v1/models) or optional local GGUF binding."""
    try:
        safe_url = assert_local_only_url(base_url)
    except LocalOnlyPolicyError as exc:
        return {"available": False, "url": base_url, "models": [], "gguf_ready": False, "error": exc.message}

    server_up = False
    models: List[str] = []
    try:
        with httpx.Client(timeout=timeout_sec) as client:
            r = client.get(f"{safe_url}/v1/models")
            if r.status_code == 200:
                server_up = True
                models = [m.get("id") for m in r.json().get("data", []) if m.get("id")]
            else:
                rh = client.get(f"{safe_url}/health")
                if rh.status_code == 200:
                    server_up = True
    except Exception:
        pass

    gguf_ready = False
    if model_path and Path(model_path).exists() and Path(model_path).suffix.lower() == ".gguf":
        try:
            import llama_cpp  # noqa: F401
            gguf_ready = True
        except ImportError:
            gguf_ready = False

    return {
        "available": server_up or gguf_ready,
        "server_running": server_up,
        "gguf_ready": gguf_ready,
        "url": safe_url,
        "models": models,
    }


def _select_loaded_model(preferred: str, loaded_models: List[str]) -> str:
    if not loaded_models:
        return preferred
    if preferred in loaded_models:
        return preferred
    pref_low = preferred.lower()
    match = next((m for m in loaded_models if pref_low in m.lower() or "qwen" in m.lower()), None)
    return match or loaded_models[0]


def _invoke_lm_studio(
    model_name: str,
    system_prompt: str,
    user_prompt: str,
    base_url: str,
    temperature: float = 0.05,
    max_retries: int = 2,
) -> Tuple[Any, str]:
    safe_url = assert_local_only_url(base_url)
    status = check_lm_studio_status(safe_url, timeout_sec=0.8)
    if not status["available"]:
        raise ConnectionError(f"LM Studio local server is not running at {safe_url}")

    chosen_model = _select_loaded_model(model_name or "qwen3-4b", status.get("models", []))
    messages = [
        {"role": "system", "content": f"{system_prompt}\n/no_think"},
        {"role": "user", "content": user_prompt},
    ]
    last_err: Optional[Exception] = None
    with httpx.Client(timeout=120.0) as client:
        for attempt in range(max_retries + 1):
            resp = client.post(
                f"{safe_url}/v1/chat/completions",
                json={
                    "model": chosen_model,
                    "temperature": temperature,
                    "messages": messages,
                },
            )
            resp.raise_for_status()
            content = resp.json().get("choices", [{}])[0].get("message", {}).get("content", "{}")
            try:
                return _extract_json_block(content), chosen_model
            except Exception as exc:
                last_err = exc
                if attempt < max_retries:
                    messages.append({"role": "assistant", "content": content[:600]})
                    messages.append({
                        "role": "user",
                        "content": "Your previous response was not valid JSON. Return ONLY strict valid JSON matching the requested schema, with no extra text.",
                    })
    raise ValueError(f"LM Studio returned malformed JSON after {max_retries + 1} attempts: {last_err}")


def _invoke_llama_cpp(
    model_name: str,
    system_prompt: str,
    user_prompt: str,
    base_url: str,
    model_path: str = "",
    temperature: float = 0.05,
    max_retries: int = 2,
) -> Tuple[Any, str]:
    safe_url = assert_local_only_url(base_url)
    status = check_llama_cpp_status(safe_url, model_path=model_path, timeout_sec=0.8)

    if status.get("server_running"):
        chosen_model = _select_loaded_model(model_name or "qwen3-4b", status.get("models", []))
        messages = [
            {"role": "system", "content": f"{system_prompt}\n/no_think"},
            {"role": "user", "content": user_prompt},
        ]
        last_err: Optional[Exception] = None
        with httpx.Client(timeout=120.0) as client:
            for attempt in range(max_retries + 1):
                resp = client.post(
                    f"{safe_url}/v1/chat/completions",
                    json={
                        "model": chosen_model,
                        "temperature": temperature,
                        "messages": messages,
                    },
                )
                resp.raise_for_status()
                content = resp.json().get("choices", [{}])[0].get("message", {}).get("content", "{}")
                try:
                    return _extract_json_block(content), chosen_model
                except Exception as exc:
                    last_err = exc
                    if attempt < max_retries:
                        messages.append({"role": "assistant", "content": content[:600]})
                        messages.append({
                            "role": "user",
                            "content": "Return ONLY strict valid JSON matching the requested schema, with no extra text.",
                        })
        raise ValueError(f"llama.cpp returned malformed JSON after {max_retries + 1} attempts: {last_err}")

    if status.get("gguf_ready") and model_path:
        from llama_cpp import Llama
        llm = Llama(model_path=model_path, n_ctx=4096, verbose=False)
        out = llm.create_chat_completion(
            messages=[
                {"role": "system", "content": f"{system_prompt}\n/no_think"},
                {"role": "user", "content": user_prompt},
            ],
            temperature=temperature,
        )
        content = out.get("choices", [{}])[0].get("message", {}).get("content", "{}")
        return _extract_json_block(content), Path(model_path).name

    raise ConnectionError(
        f"llama.cpp local server is not running at {safe_url} and no local GGUF model path is ready."
    )


def call_local_llm_chain(
    *,
    system_prompt: str,
    user_prompt: str,
    priority_chain: Optional[List[str]] = None,
    lm_studio_model: str = "qwen3-4b",
    lm_studio_base_url: str = "http://127.0.0.1:1234",
    llama_cpp_model: str = "qwen3-4b-instruct-q4_k_m.gguf",
    llama_cpp_base_url: str = "http://127.0.0.1:8080",
    llama_cpp_model_path: str = "",
) -> Tuple[Optional[Any], Dict[str, Any]]:
    """
    Execute purely local LLM inference following the exact priority:
      1. Primary: LM Studio + Qwen3 4B GGUF
      2. Secondary: llama.cpp + compatible local GGUF model
      3. Fallback: Built-in Rule-Based Local Engine (returns parsed=None)
    """
    chain = priority_chain or DEFAULT_LOCAL_PRIORITY
    for p in chain:
        assert_local_only_provider(p)

    attempts: List[Dict[str, str]] = []

    for provider in chain:
        if provider == "rule_based":
            return None, {
                "analysis_mode": "rule_based_fallback" if attempts else "rule_based_local",
                "provider_used": "rule_based",
                "fallback_used": True,
                "fallback_reason": (
                    " ; ".join(f"{a['provider']}: {a['reason']}" for a in attempts)
                    if attempts
                    else "Configured for built-in rule-based local engine."
                ),
                "attempts": attempts,
            }

        if provider == "lm_studio":
            try:
                parsed, used_model = _invoke_lm_studio(
                    model_name=lm_studio_model,
                    system_prompt=system_prompt,
                    user_prompt=user_prompt,
                    base_url=lm_studio_base_url,
                )
                return parsed, {
                    "analysis_mode": "lm_studio_local",
                    "provider_used": "lm_studio",
                    "model_used": used_model,
                    "fallback_used": False,
                    "fallback_reason": None,
                    "attempts": attempts,
                }
            except LocalOnlyPolicyError:
                raise
            except Exception as exc:
                attempts.append({"provider": "lm_studio", "reason": str(exc)})
                continue

        if provider == "llama_cpp":
            try:
                parsed, used_model = _invoke_llama_cpp(
                    model_name=llama_cpp_model,
                    system_prompt=system_prompt,
                    user_prompt=user_prompt,
                    base_url=llama_cpp_base_url,
                    model_path=llama_cpp_model_path,
                )
                return parsed, {
                    "analysis_mode": "llama_cpp_local",
                    "provider_used": "llama_cpp",
                    "model_used": used_model,
                    "fallback_used": len(attempts) > 0,
                    "fallback_reason": (
                        "Switched to llama.cpp after: " + "; ".join(f"{a['provider']}: {a['reason']}" for a in attempts)
                        if attempts
                        else None
                    ),
                    "attempts": attempts,
                }
            except LocalOnlyPolicyError:
                raise
            except Exception as exc:
                attempts.append({"provider": "llama_cpp", "reason": str(exc)})
                continue

    return None, {
        "analysis_mode": "rule_based_fallback",
        "provider_used": "rule_based",
        "fallback_used": True,
        "fallback_reason": (
            " ; ".join(f"{a['provider']}: {a['reason']}" for a in attempts)
            if attempts
            else "No local LLM server running; continued with built-in rule-based engine."
        ),
        "attempts": attempts,
    }
