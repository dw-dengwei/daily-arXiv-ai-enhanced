"""Runtime configuration shared by the paper-enhancement job."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, List, Optional, Tuple
from urllib.parse import urlparse

TOPICS_CONFIG_PATH = Path(__file__).resolve().parent.parent / "heat_tracker" / "topics.json"


STRICT_OPENAI_HOSTS = (
    "openai.com",
    "openai.azure.com",
)

THINKING_DISABLE_HOSTS = (
    "volces.com",
    "deepseek.com",
    "bigmodel.cn",
)

THINKING_MODEL_PREFIXES = (
    "deepseek",
    "doubao-seed",
    "glm-4.5",
    "glm-4.6",
    "glm-4.7",
    "glm-5",
)


def _hostname_matches(hostname: str, domains: tuple[str, ...]) -> bool:
    normalized = hostname.lower().rstrip(".")
    return any(
        normalized == domain or normalized.endswith(f".{domain}")
        for domain in domains
    )


def _should_disable_thinking(model_name: str, base_url: str) -> bool:
    """Return True when thinking mode must be disabled for forced tool_choice."""
    hostname = urlparse(base_url).hostname or ""
    if _hostname_matches(hostname, STRICT_OPENAI_HOSTS):
        return False
    if _hostname_matches(hostname, THINKING_DISABLE_HOSTS):
        return True
    normalized_model = model_name.strip().lower().rsplit("/", 1)[-1]
    return normalized_model.startswith(THINKING_MODEL_PREFIXES)


def build_chat_openai_kwargs(model_name: str, base_url: str, api_key: str) -> dict:
    """Build provider-safe ChatOpenAI settings from workflow configuration."""
    model_name = model_name.strip()
    base_url = base_url.strip().rstrip("/")
    api_key = api_key.strip()

    missing = [
        name
        for name, value in (
            ("MODEL_NAME", model_name),
            ("OPENAI_BASE_URL", base_url),
            ("OPENAI_API_KEY", api_key),
        )
        if not value
    ]
    if missing:
        raise ValueError(f"Missing required configuration: {', '.join(missing)}")

    kwargs = {
        "model": model_name,
        "base_url": base_url,
        "api_key": api_key,
    }
    if _should_disable_thinking(model_name, base_url):
        kwargs["extra_body"] = {"thinking": {"type": "disabled"}}
    return kwargs


def extract_partial_ai_fields(
    validation_errors: list[dict], allowed_fields: tuple[str, ...]
) -> dict[str, str]:
    """Recover valid string fields from Pydantic ValidationError.errors() payloads."""
    partial: dict[str, str] = {}
    for err in validation_errors:
        candidate = err.get("input")
        if not isinstance(candidate, dict):
            continue
        for field in allowed_fields:
            value = candidate.get(field)
            if isinstance(value, str) and value.strip():
                partial[field] = value
    return partial


def raise_if_processing_failed(errors: list[str]) -> None:
    """Make a failed AI batch fail the workflow instead of publishing placeholders."""
    if errors:
        raise RuntimeError(f"{len(errors)} paper(s) failed AI enhancement: {errors[0]}")


def load_topic_catalog(config_path: Path = TOPICS_CONFIG_PATH) -> List[dict]:
    """Load canonical primary research areas from shared `heat_tracker/topics.json`."""
    try:
        raw = json.loads(config_path.read_text(encoding="utf-8"))
        topics = raw.get("topics") or []
        return [
            {"id": str(t["id"]), "zh": str(t.get("zh") or t["id"]), "en": str(t.get("en") or t["id"])}
            for t in topics
            if isinstance(t, dict) and t.get("id")
        ]
    except Exception:
        return []


def build_topics_field_description(config_path: Path = TOPICS_CONFIG_PATH) -> str:
    """Build concise enum instruction for structured LLM topic tagging."""
    catalog = load_topic_catalog(config_path)
    if not catalog:
        return "Optional list of 1 to 2 primary research area IDs; return [] if none fit."
    choices = ", ".join(f"{t['id']} ({t['en']})" for t in catalog)
    return (
        "Select 1 to 2 most relevant primary research area IDs strictly from this fixed list "
        "(use exact snake_case IDs, ordered by relevance; return [] if none clearly fit): "
        f"{choices}"
    )


def normalize_llm_topics(
    raw: Any,
    valid_ids: Optional[Tuple[str, ...]] = None,
    max_topics: int = 2,
) -> List[str]:
    """Safely normalize LLM-returned topic IDs against canonical `topics.json` without ever raising."""
    if valid_ids is None:
        valid_set = {t["id"] for t in load_topic_catalog()}
    else:
        valid_set = set(valid_ids)
    if not valid_set or raw is None:
        return []

    if isinstance(raw, str):
        candidates = [p.strip() for p in re.split(r"[,;\n|]+", raw) if p.strip()]
    elif isinstance(raw, (list, tuple, set)):
        candidates = [str(x).strip() for x in raw if x is not None and str(x).strip()]
    else:
        return []

    out: List[str] = []
    seen = set()
    for item in candidates:
        # Handle models that echo "embodied_world (Embodied AI...)" instead of bare ID
        token = item.strip().strip("\"'`[]()").split()[0].strip("\"'`[]():,.")
        token = token.lower()
        if token in valid_set and token not in seen:
            seen.add(token)
            out.append(token)
            if len(out) >= max_topics:
                break
    return out
