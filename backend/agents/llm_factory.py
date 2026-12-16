"""Multi-Tier LLM Factory, Runtime Failover & Telemetry Module.

Implements a configurable ordered 3-tier LLM failover chain, defaulting to
speed-first order via LLM_PROVIDER_ORDER:
  Tier 1 (Primary)  : Groq            (GROQ_API_KEY)
  Tier 2 (Secondary): Google Gemini   (GEMINI_API_KEY)
  Tier 3 (Tertiary) : NVIDIA Nemotron (NVIDIA_API_KEY)

Tracks concurrency-safe per-request telemetry via contextvars.ContextVar and
falls back gracefully to deterministic mode only when zero tiers are configured.
If one or more tiers are configured and ALL configured tiers fail at runtime,
raises AllLLMProvidersFailedError (mapped to HTTP 503 at the API boundary).
"""

from contextvars import ContextVar, Token
from dataclasses import dataclass, field
import logging
import os
import time
from typing import Any, Callable, Dict, Iterator, List, Optional, Tuple
from langchain_core.language_models.chat_models import BaseChatModel

from backend.config import (
    AGGREGATOR_MODEL,
    DEFAULT_LLM_PROVIDER_ORDER,
    GEMINI_API_KEY,
    GEMINI_BASE_URL,
    GEMINI_MODEL,
    GROQ_API_KEY,
    GROQ_BASE_URL,
    GROQ_MODEL,
    LLM_MAX_RETRIES,
    LLM_PROVIDER_ORDER,
    LLM_REQUEST_TIMEOUT,
    NVIDIA_API_KEY,
    NVIDIA_BASE_URL,
    NVIDIA_MODEL,
    RECOVERY_MODEL,
    SUPERVISOR_MODEL,
)
from backend.utils.redaction import redact_sensitive_text

logger = logging.getLogger(__name__)


# ============================================================================
# Domain Exception & Per-Request ContextVar Telemetry
# ============================================================================

class AllLLMProvidersFailedError(RuntimeError):
    """Raised when one or more LLM tiers are configured and every configured tier fails."""

    def __init__(
        self,
        message: str = "All configured LLM providers failed to respond.",
        provider_errors: Optional[List[Dict[str, str]]] = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.provider_errors = provider_errors or []


@dataclass
class LLMTelemetryState:
    """Concurrency-safe per-request LLM runtime telemetry."""

    provider_used: str = "deterministic_fallback"
    model_used: str = "none"
    fallback_triggered: bool = False
    llm_latency_ms: int = 0
    is_live_llm: bool = False
    failed_providers: List[str] = field(default_factory=list)
    node_providers: Dict[str, str] = field(default_factory=dict)
    node_models: Dict[str, str] = field(default_factory=dict)


_LLM_TELEMETRY_VAR: ContextVar[Optional[LLMTelemetryState]] = ContextVar(
    "paypilot_llm_telemetry",
    default=None,
)


def begin_llm_telemetry() -> Token:
    """Initializes a fresh per-request LLMTelemetryState in the active context."""
    return _LLM_TELEMETRY_VAR.set(LLMTelemetryState())


def end_llm_telemetry(token: Token) -> None:
    """Restores the previous ContextVar token cleanly."""
    _LLM_TELEMETRY_VAR.reset(token)


def get_llm_telemetry() -> Dict[str, Any]:
    """Returns a snapshot of the active request's runtime LLM telemetry."""
    state = _LLM_TELEMETRY_VAR.get()
    if state is None:
        return {
            "provider_used": "deterministic_fallback",
            "model_used": "none",
            "fallback_triggered": False,
            "llm_latency_ms": 0,
            "is_live_llm": False,
            "failed_providers": [],
            "node_providers": {},
            "node_models": {},
        }
    return {
        "provider_used": state.provider_used,
        "model_used": state.model_used,
        "fallback_triggered": state.fallback_triggered,
        "llm_latency_ms": int(state.llm_latency_ms),
        "is_live_llm": state.is_live_llm,
        "failed_providers": list(state.failed_providers),
        "node_providers": dict(state.node_providers),
        "node_models": dict(state.node_models),
    }


def record_llm_telemetry(
    provider_used: str,
    model_used: str,
    latency_ms: int,
    fallback_triggered: bool = False,
    failed_providers: Optional[List[str]] = None,
    node_type: Optional[str] = None,
    is_live_llm: bool = True,
) -> None:
    """Updates the active request's ContextVar telemetry (no-op if no context active)."""
    state = _LLM_TELEMETRY_VAR.get()
    if state is None:
        return

    state.llm_latency_ms += max(0, int(latency_ms))
    state.provider_used = provider_used
    state.model_used = model_used
    state.is_live_llm = is_live_llm
    if fallback_triggered:
        state.fallback_triggered = True
    if failed_providers:
        for fp in failed_providers:
            if fp not in state.failed_providers:
                state.failed_providers.append(fp)
    if node_type:
        state.node_providers[node_type] = provider_used
        state.node_models[node_type] = model_used


# ============================================================================
# Key & Error Validation Helpers
# ============================================================================

def is_valid_key(key: Optional[str]) -> bool:
    """Checks if an API key is present, non-empty, and is not a placeholder."""
    if not key or not isinstance(key, str):
        return False
    stripped = key.strip()
    if not stripped:
        return False
    if stripped.startswith("your_") or stripped.startswith("<") or "placeholder" in stripped.lower():
        return False
    return True


def _resolve_nvidia_model(node_type: Optional[str] = None, explicit_model: Optional[str] = None) -> str:
    if explicit_model:
        return explicit_model.strip()
    if node_type == "supervisor":
        return os.getenv("SUPERVISOR_MODEL", SUPERVISOR_MODEL or "nvidia/nemotron-3.5-lightning-30b-a3b").strip()
    if node_type == "aggregator":
        return os.getenv("AGGREGATOR_MODEL", AGGREGATOR_MODEL or "nvidia/nemotron-3.5-lightning-30b-a3b").strip()
    if node_type == "recovery":
        return os.getenv("RECOVERY_MODEL", RECOVERY_MODEL or "nvidia/nemotron-3.5-lightning-30b-a3b").strip()
    return os.getenv("NVIDIA_MODEL", NVIDIA_MODEL or "nvidia/nemotron-3.5-lightning-30b-a3b").strip()


def _wrap_traced_llm(
    raw_llm: BaseChatModel,
    provider: str,
    model: str,
    node: Optional[str] = None,
) -> BaseChatModel:
    """Wraps invoke/ainvoke on the ChatModel instance with distributed tracing while preserving class type."""
    if raw_llm is None:
        return None

    orig_invoke = raw_llm.invoke
    orig_ainvoke = getattr(raw_llm, "ainvoke", None)

    def traced_invoke(input: Any, config: Any = None, **kwargs: Any) -> Any:
        from backend.observability.tracing import trace_span
        meta = {"provider": provider, "model": model, "node": node or "general"}
        with trace_span("llm.generate", component="llm", metadata=meta):
            return orig_invoke(input, config=config, **kwargs)

    try:
        object.__setattr__(raw_llm, "invoke", traced_invoke)
    except Exception:
        try:
            setattr(raw_llm, "invoke", traced_invoke)
        except Exception:
            pass

    if orig_ainvoke:
        async def traced_ainvoke(input: Any, config: Any = None, **kwargs: Any) -> Any:
            from backend.observability.tracing import trace_span
            meta = {"provider": provider, "model": model, "node": node or "general"}
            with trace_span("llm.generate", component="llm", metadata=meta):
                return await orig_ainvoke(input, config=config, **kwargs)
        try:
            object.__setattr__(raw_llm, "ainvoke", traced_ainvoke)
        except Exception:
            try:
                setattr(raw_llm, "ainvoke", traced_ainvoke)
            except Exception:
                pass

    return raw_llm


# ============================================================================
# Provider Client Builders (Tier 1: NVIDIA, Tier 2: Groq, Tier 3: Gemini)
# ============================================================================

def _build_nvidia_client(
    api_key: str,
    model: str,
    temperature: float,
    max_tokens: int,
    timeout_sec: float,
    node_type: Optional[str] = None,
) -> Optional[BaseChatModel]:
    base_url = os.getenv("NVIDIA_BASE_URL", NVIDIA_BASE_URL or "https://integrate.api.nvidia.com/v1").strip()
    try:
        from langchain_nvidia_ai_endpoints import ChatNVIDIA
        raw_llm = ChatNVIDIA(
            model=model,
            api_key=api_key,
            base_url=base_url,
            temperature=temperature,
            timeout=timeout_sec,
            max_tokens=max_tokens,
            model_kwargs={"chat_template_kwargs": {"enable_thinking": False}},
        )
        logger.info(f"Initialized ChatNVIDIA with model '{model}'.")
        return _wrap_traced_llm(raw_llm, provider="nvidia-nemotron", model=model, node=node_type)
    except Exception as e1:
        logger.warning(f"ChatNVIDIA initialization notice ({type(e1).__name__}), attempting ChatOpenAI with NVIDIA endpoint...")
        try:
            from langchain_openai import ChatOpenAI
            from pydantic import SecretStr
            raw_llm = ChatOpenAI(
                model=model,
                api_key=SecretStr(api_key),
                base_url=base_url,
                temperature=temperature,
                timeout=timeout_sec,
                max_completion_tokens=max_tokens,
                max_retries=0,
                extra_body={"chat_template_kwargs": {"enable_thinking": False}},
            )
            logger.info(f"Initialized ChatOpenAI with NVIDIA endpoint and model '{model}'.")
            return _wrap_traced_llm(raw_llm, provider="nvidia-nemotron", model=model, node=node_type)
        except Exception as e2:
            logger.error(f"Failed to initialize NVIDIA LLM via ChatOpenAI: {type(e2).__name__}")
            return None


def _build_openai_compat_client(
    provider_id: str,
    api_key: str,
    model: str,
    base_url: str,
    temperature: float,
    max_tokens: int,
    timeout_sec: float,
    node_type: Optional[str] = None,
) -> Optional[BaseChatModel]:
    try:
        from langchain_openai import ChatOpenAI
        from pydantic import SecretStr
        extra_kwargs: Dict[str, Any] = {}
        if provider_id == "groq":
            extra_kwargs["reasoning_effort"] = "low"
        elif provider_id == "gemini-flash":
            extra_kwargs["reasoning_effort"] = "none"

        raw_llm = ChatOpenAI(
            model=model,
            api_key=SecretStr(api_key),
            base_url=base_url,
            temperature=temperature,
            timeout=timeout_sec,
            max_completion_tokens=max_tokens,
            max_retries=0,
            **extra_kwargs,
        )
        logger.info(f"Initialized {provider_id} ChatOpenAI client with model '{model}'.")
        return _wrap_traced_llm(raw_llm, provider=provider_id, model=model, node=node_type)
    except Exception as exc:
        logger.error(f"Failed to initialize {provider_id} LLM client: {type(exc).__name__}")
        return None


_PROVIDER_ALIASES: Dict[str, str] = {
    "groq": "groq",
    "gemini": "gemini-flash",
    "gemini-flash": "gemini-flash",
    "google": "gemini-flash",
    "nvidia": "nvidia-nemotron",
    "nvidia-nemotron": "nvidia-nemotron",
    "nemotron": "nvidia-nemotron",
}


def get_llm_provider_order() -> List[str]:
    """Resolves the configured LLM failover chain from LLM_PROVIDER_ORDER (speed-first default)."""
    raw_order = os.getenv("LLM_PROVIDER_ORDER", LLM_PROVIDER_ORDER or DEFAULT_LLM_PROVIDER_ORDER).strip()
    ordered: List[str] = []
    for token in raw_order.split(","):
        norm = _PROVIDER_ALIASES.get(token.strip().lower())
        if norm and norm not in ordered:
            ordered.append(norm)
        elif token.strip():
            logger.warning(f"Ignoring unknown provider in LLM_PROVIDER_ORDER: '{token.strip()}'")
    if not ordered:
        return ["groq", "gemini-flash", "nvidia-nemotron"]
    return ordered


@dataclass(frozen=True)
class ProviderTier:
    """Descriptor for an ordered runtime LLM failover tier."""

    tier_index: int
    provider_id: str
    model_name: str
    api_key: str
    build_client: Callable[[], Optional[BaseChatModel]]


def get_configured_provider_tiers(
    node_type: Optional[str] = None,
    temperature: float = 0.0,
    max_tokens: Optional[int] = 2048,
    explicit_nvidia_key: Optional[str] = None,
    explicit_model: Optional[str] = None,
) -> List[ProviderTier]:
    """Builds the ordered list of configured LLM tiers according to LLM_PROVIDER_ORDER."""
    tokens_limit = max_tokens or 2048
    timeout_sec = float(os.getenv("LLM_REQUEST_TIMEOUT", LLM_REQUEST_TIMEOUT))
    provider_order = get_llm_provider_order()
    tiers: List[ProviderTier] = []

    nv_key = explicit_nvidia_key.strip() if explicit_nvidia_key is not None else os.getenv("NVIDIA_API_KEY", NVIDIA_API_KEY or "").strip()
    gq_key = os.getenv("GROQ_API_KEY", GROQ_API_KEY or "").strip()
    gm_key = os.getenv("GEMINI_API_KEY", GEMINI_API_KEY or "").strip()

    for provider_id in provider_order:
        if provider_id == "groq" and is_valid_key(gq_key):
            gq_model = os.getenv("GROQ_MODEL", GROQ_MODEL or "openai/gpt-oss-120b").strip()
            gq_base = os.getenv("GROQ_BASE_URL", GROQ_BASE_URL or "https://api.groq.com/openai/v1").strip()
            tiers.append(
                ProviderTier(
                    tier_index=len(tiers) + 1,
                    provider_id="groq",
                    model_name=gq_model,
                    api_key=gq_key,
                    build_client=lambda k=gq_key, m=gq_model, b=gq_base: _build_openai_compat_client(
                        provider_id="groq",
                        api_key=k,
                        model=m,
                        base_url=b,
                        temperature=temperature,
                        max_tokens=tokens_limit,
                        timeout_sec=timeout_sec,
                        node_type=node_type,
                    ),
                )
            )
        elif provider_id == "gemini-flash" and is_valid_key(gm_key):
            gm_model = os.getenv("GEMINI_MODEL", GEMINI_MODEL or "gemini-2.5-flash").strip()
            gm_base = os.getenv("GEMINI_BASE_URL", GEMINI_BASE_URL or "https://generativelanguage.googleapis.com/v1beta/openai/").strip()
            tiers.append(
                ProviderTier(
                    tier_index=len(tiers) + 1,
                    provider_id="gemini-flash",
                    model_name=gm_model,
                    api_key=gm_key,
                    build_client=lambda k=gm_key, m=gm_model, b=gm_base: _build_openai_compat_client(
                        provider_id="gemini-flash",
                        api_key=k,
                        model=m,
                        base_url=b,
                        temperature=temperature,
                        max_tokens=tokens_limit,
                        timeout_sec=timeout_sec,
                        node_type=node_type,
                    ),
                )
            )
        elif provider_id == "nvidia-nemotron" and is_valid_key(nv_key):
            nv_model = _resolve_nvidia_model(node_type=node_type, explicit_model=explicit_model)
            tiers.append(
                ProviderTier(
                    tier_index=len(tiers) + 1,
                    provider_id="nvidia-nemotron",
                    model_name=nv_model,
                    api_key=nv_key,
                    build_client=lambda k=nv_key, m=nv_model: _build_nvidia_client(
                        api_key=k,
                        model=m,
                        temperature=temperature,
                        max_tokens=tokens_limit,
                        timeout_sec=timeout_sec,
                        node_type=node_type,
                    ),
                )
            )

    return tiers


def get_llm(
    model: Optional[str] = None,
    node_type: Optional[str] = None,
    temperature: float = 0.0,
    max_tokens: Optional[int] = 2048,
    api_key: Optional[str] = None,
    provider: Optional[str] = None,
) -> Optional[BaseChatModel]:
    """Returns the highest-priority initialized LangChain ChatModel (backward-compatible).

    Args:
        model: Optional explicit model name override.
        node_type: Optional agent node identifier ('supervisor', 'aggregator', 'recovery').
        temperature: Sampling temperature (0.0 for deterministic analysis).
        max_tokens: Maximum completion tokens (default 2048 for full executive reports).
        api_key: Optional explicit NVIDIA API key override.
        provider: Optional provider filter ('nvidia', 'groq', 'gemini', 'auto', or None).

    Returns:
        BaseChatModel instance, or None if no valid API key is available.
    """
    norm_provider = provider.strip().lower() if provider is not None else None
    allowed_providers = {"nvidia", "nvidia-nemotron", "groq", "gemini", "gemini-flash", "auto"}
    if norm_provider is not None and norm_provider not in allowed_providers:
        logger.warning(f"Unsupported LLM provider '{provider}'.")
        return None

    tiers = get_configured_provider_tiers(
        node_type=node_type,
        temperature=temperature,
        max_tokens=max_tokens,
        explicit_nvidia_key=api_key,
        explicit_model=model,
    )
    if norm_provider and norm_provider != "auto":
        tiers = [t for t in tiers if norm_provider in t.provider_id or t.provider_id.startswith(norm_provider)]

    for tier in tiers:
        client = tier.build_client()
        if client is not None:
            return client

    if not tiers:
        logger.info("No valid LLM provider keys configured. Operating in deterministic fallback mode.")
    return None


def invoke_with_failover(
    messages: List[Any],
    node_type: str,
    temperature: float = 0.0,
    max_tokens: Optional[int] = 2048,
    primary_llm_override: Optional[BaseChatModel] = None,
    max_retries: Optional[int] = None,
) -> Optional[Tuple[Any, str, str]]:
    """Executes an LLM call across the 3-tier failover chain with per-request telemetry.

    Returns:
        Tuple of (raw_response, provider_used, model_used) on success,
        or None if zero LLM tiers are configured (offline deterministic mode).

    Raises:
        AllLLMProvidersFailedError: When >=1 tiers are configured and every tier fails.
    """
    from backend.observability.metrics import record_error, record_llm_call, record_retry
    from backend.utils.resilience import execute_with_retry, nvidia_circuit_breaker

    retries = LLM_MAX_RETRIES if max_retries is None else max_retries

    # Support legacy unit tests that explicitly patch node-level get_llm() to a MagicMock
    if primary_llm_override is not None:
        t0 = time.perf_counter()
        res = execute_with_retry(
            lambda: primary_llm_override.invoke(messages),
            max_retries=retries,
            on_retry=lambda att, exc, d: record_retry(),
        )
        lat_ms = max(1, int(round((time.perf_counter() - t0) * 1000)))
        raw_model = getattr(primary_llm_override, "model", None) or getattr(primary_llm_override, "model_name", None)
        if isinstance(raw_model, str) and raw_model.strip():
            model_label = raw_model.replace(" (mocked)", "").strip()
        else:
            model_label = _resolve_nvidia_model(node_type=node_type)
        record_llm_telemetry(
            provider_used="nvidia-nemotron",
            model_used=model_label,
            latency_ms=lat_ms,
            fallback_triggered=False,
            node_type=node_type,
            is_live_llm=True,
        )
        return res, "nvidia-nemotron", model_label

    tiers = get_configured_provider_tiers(
        node_type=node_type,
        temperature=temperature,
        max_tokens=max_tokens,
    )
    if not tiers:
        return None

    failed_providers: List[str] = []
    provider_errors: List[Dict[str, str]] = []

    for tier in tiers:
        if tier.provider_id == "nvidia-nemotron" and not nvidia_circuit_breaker.can_execute():
            logger.warning("Tier 1 (nvidia-nemotron) circuit breaker is OPEN; failing over to next configured tier.")
            failed_providers.append(tier.provider_id)
            provider_errors.append({"provider": tier.provider_id, "error": "circuit_breaker_open"})
            continue

        t0 = time.perf_counter()
        try:
            client = tier.build_client()
            if client is None:
                raise RuntimeError(f"Client initialization returned None for {tier.provider_id}")

            raw_res = execute_with_retry(
                lambda c=client: c.invoke(messages),
                max_retries=retries,
                on_retry=lambda att, exc, d: record_retry(),
            )
            lat_ms = max(1, int(round((time.perf_counter() - t0) * 1000)))

            if tier.provider_id == "nvidia-nemotron":
                nvidia_circuit_breaker.record_success()

            fallback_triggered = any(fp == "nvidia-nemotron" for fp in failed_providers) or len(failed_providers) > 0
            record_llm_call(duration_ms=float(lat_ms), success=True, is_timeout=False, is_fallback=fallback_triggered)
            record_llm_telemetry(
                provider_used=tier.provider_id,
                model_used=tier.model_name,
                latency_ms=lat_ms,
                fallback_triggered=fallback_triggered,
                failed_providers=failed_providers,
                node_type=node_type,
                is_live_llm=True,
            )
            if fallback_triggered:
                logger.warning(
                    f"LLM failover succeeded on node '{node_type}': served by '{tier.provider_id}' "
                    f"(model='{tier.model_name}') after failure of {failed_providers}."
                )
            return raw_res, tier.provider_id, tier.model_name

        except Exception as exc:
            lat_ms = max(1, int(round((time.perf_counter() - t0) * 1000)))
            if tier.provider_id == "nvidia-nemotron":
                nvidia_circuit_breaker.record_failure()

            safe_msg = redact_sensitive_text(str(exc))[:180]
            exc_name = type(exc).__name__
            is_timeout = "timeout" in safe_msg.lower() or "timed out" in safe_msg.lower() or "timeout" in exc_name.lower()

            record_llm_call(duration_ms=float(lat_ms), success=False, is_timeout=is_timeout, is_fallback=True)
            record_error("timeout" if is_timeout else "provider_error")
            record_llm_telemetry(
                provider_used=tier.provider_id,
                model_used=tier.model_name,
                latency_ms=lat_ms,
                fallback_triggered=False,
                failed_providers=[tier.provider_id],
                node_type=node_type,
                is_live_llm=False,
            )

            failed_providers.append(tier.provider_id)
            provider_errors.append({"provider": tier.provider_id, "error": f"{exc_name}: {safe_msg}"})
            logger.warning(
                f"LLM tier '{tier.provider_id}' failed on node '{node_type}' ({exc_name}: {safe_msg}); "
                f"attempting next configured tier if available."
            )

    raise AllLLMProvidersFailedError(
        message="All configured LLM providers failed during analysis. Please try again shortly.",
        provider_errors=provider_errors,
    )


def invoke_agent_llm(
    module_get_llm: Callable[..., Optional[BaseChatModel]],
    messages: List[Any],
    node_type: str,
    temperature: float = 0.0,
    max_tokens: Optional[int] = 2048,
) -> Optional[Tuple[Any, str, str]]:
    """Dispatches an agent LLM call, honoring module-level test patches on get_llm or running 3-tier failover."""
    if module_get_llm is not get_llm:
        override = module_get_llm(node_type=node_type, temperature=temperature, max_tokens=max_tokens)
        if override is None:
            return None
        return invoke_with_failover(
            messages=messages,
            node_type=node_type,
            temperature=temperature,
            max_tokens=max_tokens,
            primary_llm_override=override,
        )
    return invoke_with_failover(
        messages=messages,
        node_type=node_type,
        temperature=temperature,
        max_tokens=max_tokens,
    )


def _iter_client_text_chunks(client: Any, messages: List[Any], retries: int, on_retry: Callable[..., None]) -> Iterator[str]:
    """Yields text deltas from client.stream(messages), falling back cleanly to .invoke() if unsupported."""
    from backend.utils.resilience import execute_with_retry

    yielded_any = False
    stream_fn = getattr(client, "stream", None)
    if callable(stream_fn):
        try:
            stream_iter = stream_fn(messages)
            for chunk in stream_iter:
                content = getattr(chunk, "content", None)
                if isinstance(content, str) and content:
                    yielded_any = True
                    yield content
            if yielded_any:
                return
        except (NotImplementedError, TypeError):
            if yielded_any:
                raise

    raw_res = execute_with_retry(
        lambda c=client: c.invoke(messages),
        max_retries=retries,
        on_retry=on_retry,
    )
    full_text = getattr(raw_res, "content", str(raw_res)) or ""
    if isinstance(full_text, str) and full_text:
        chunk_size = 80
        for idx in range(0, len(full_text), chunk_size):
            yield full_text[idx : idx + chunk_size]


def stream_agent_llm(
    module_get_llm: Callable[..., Optional[BaseChatModel]],
    messages: List[Any],
    node_type: str,
    temperature: float = 0.1,
    max_tokens: Optional[int] = 900,
    max_retries: Optional[int] = None,
) -> Iterator[Tuple[str, str, str, bool]]:
    """Streams LLM text deltas across the 3-tier failover chain with ContextVar telemetry.

    Yields:
        Tuple of (delta_text, provider_used, model_used, is_done).
        When zero tiers are configured, yields nothing cleanly.

    Raises:
        AllLLMProvidersFailedError: When >=1 tiers are configured and every tier fails before emitting.
    """
    from backend.observability.metrics import record_error, record_llm_call, record_retry
    from backend.utils.resilience import execute_with_retry, nvidia_circuit_breaker

    retries = LLM_MAX_RETRIES if max_retries is None else max_retries

    if module_get_llm is not get_llm:
        override = module_get_llm(node_type=node_type, temperature=temperature, max_tokens=max_tokens)
        if override is None:
            return
        t0 = time.perf_counter()
        raw_model = getattr(override, "model", None) or getattr(override, "model_name", None)
        model_label = str(raw_model).replace(" (mocked)", "").strip() if isinstance(raw_model, str) and raw_model.strip() else _resolve_nvidia_model(node_type=node_type)
        for delta in _iter_client_text_chunks(override, messages, retries, lambda att, exc, d: record_retry()):
            yield delta, "nvidia-nemotron", model_label, False
        lat_ms = max(1, int(round((time.perf_counter() - t0) * 1000)))
        record_llm_telemetry(
            provider_used="nvidia-nemotron",
            model_used=model_label,
            latency_ms=lat_ms,
            fallback_triggered=False,
            node_type=node_type,
            is_live_llm=True,
        )
        yield "", "nvidia-nemotron", model_label, True
        return

    tiers = get_configured_provider_tiers(
        node_type=node_type,
        temperature=temperature,
        max_tokens=max_tokens,
    )
    if not tiers:
        return

    failed_providers: List[str] = []
    provider_errors: List[Dict[str, str]] = []

    for tier in tiers:
        if tier.provider_id == "nvidia-nemotron" and not nvidia_circuit_breaker.can_execute():
            logger.warning("Tier (nvidia-nemotron) circuit breaker is OPEN during stream; failing over.")
            failed_providers.append(tier.provider_id)
            provider_errors.append({"provider": tier.provider_id, "error": "circuit_breaker_open"})
            continue

        t0 = time.perf_counter()
        emitted_from_tier = False
        try:
            client = tier.build_client()
            if client is None:
                raise RuntimeError(f"Client initialization returned None for {tier.provider_id}")

            for delta in _iter_client_text_chunks(client, messages, retries, lambda att, exc, d: record_retry()):
                emitted_from_tier = True
                yield delta, tier.provider_id, tier.model_name, False

            lat_ms = max(1, int(round((time.perf_counter() - t0) * 1000)))
            if tier.provider_id == "nvidia-nemotron":
                nvidia_circuit_breaker.record_success()

            fallback_triggered = len(failed_providers) > 0
            record_llm_call(duration_ms=float(lat_ms), success=True, is_timeout=False, is_fallback=fallback_triggered)
            record_llm_telemetry(
                provider_used=tier.provider_id,
                model_used=tier.model_name,
                latency_ms=lat_ms,
                fallback_triggered=fallback_triggered,
                failed_providers=failed_providers,
                node_type=node_type,
                is_live_llm=True,
            )
            yield "", tier.provider_id, tier.model_name, True
            return

        except Exception as exc:
            lat_ms = max(1, int(round((time.perf_counter() - t0) * 1000)))
            if tier.provider_id == "nvidia-nemotron":
                nvidia_circuit_breaker.record_failure()

            safe_msg = redact_sensitive_text(str(exc))[:180]
            exc_name = type(exc).__name__
            is_timeout = "timeout" in safe_msg.lower() or "timed out" in safe_msg.lower() or "timeout" in exc_name.lower()

            record_llm_call(duration_ms=float(lat_ms), success=False, is_timeout=is_timeout, is_fallback=True)
            record_error("timeout" if is_timeout else "provider_error")
            record_llm_telemetry(
                provider_used=tier.provider_id,
                model_used=tier.model_name,
                latency_ms=lat_ms,
                fallback_triggered=False,
                failed_providers=[tier.provider_id],
                node_type=node_type,
                is_live_llm=False,
            )

            failed_providers.append(tier.provider_id)
            provider_errors.append({"provider": tier.provider_id, "error": f"{exc_name}: {safe_msg}"})
            logger.warning(
                f"Streaming LLM tier '{tier.provider_id}' failed ({exc_name}: {safe_msg}); "
                f"{'cannot fail over mid-stream' if emitted_from_tier else 'failing over to next configured tier'}."
            )
            if emitted_from_tier:
                break

    raise AllLLMProvidersFailedError(
        message="All configured LLM providers failed during streaming analysis. Please try again shortly.",
        provider_errors=provider_errors,
    )


def get_llm_info() -> Dict[str, Any]:
    """Returns metadata about the currently configured LLM providers and status.

    Never exposes secret API keys.
    """
    nv_key = os.getenv("NVIDIA_API_KEY", NVIDIA_API_KEY or "").strip()
    gq_key = os.getenv("GROQ_API_KEY", GROQ_API_KEY or "").strip()
    gm_key = os.getenv("GEMINI_API_KEY", GEMINI_API_KEY or "").strip()

    has_nvidia = is_valid_key(nv_key)
    has_groq = is_valid_key(gq_key)
    has_gemini = is_valid_key(gm_key)

    tiers = get_configured_provider_tiers(temperature=0.0)
    configured_tiers = [t.provider_id for t in tiers]
    active_llm = get_llm(temperature=0.0)

    if active_llm is not None and tiers:
        top_tier = tiers[0]
        if top_tier.provider_id == "nvidia-nemotron":
            provider_name = "nvidia"
            status_reason = "NVIDIA Live LLM active"
        elif top_tier.provider_id == "groq":
            provider_name = "groq"
            status_reason = "Groq Live LLM active (Primary)"
        else:
            provider_name = "gemini-flash"
            status_reason = "Gemini Flash Live LLM active"
        model_name = top_tier.model_name
    else:
        provider_name = "deterministic_fallback"
        model_name = "none"
        status_reason = "No LLM provider API keys configured"

    return {
        "provider": provider_name,
        "active_provider": provider_name,
        "configured_provider": provider_name if provider_name != "deterministic_fallback" else "nvidia",
        "provider_order": get_llm_provider_order(),
        "configured_tiers": configured_tiers,
        "model": model_name,
        "active_model": model_name,
        "supervisor_model": os.getenv("SUPERVISOR_MODEL", SUPERVISOR_MODEL or "nvidia/nemotron-3.5-lightning-30b-a3b"),
        "aggregator_model": os.getenv("AGGREGATOR_MODEL", AGGREGATOR_MODEL or "nvidia/nemotron-3.5-lightning-30b-a3b"),
        "recovery_model": os.getenv("RECOVERY_MODEL", RECOVERY_MODEL or "nvidia/nemotron-3.5-lightning-30b-a3b"),
        "is_llm_active": active_llm is not None,
        "is_live_llm": active_llm is not None,
        "nvidia_key_present": has_nvidia,
        "groq_key_present": has_groq,
        "gemini_key_present": has_gemini,
        "status_reason": status_reason,
    }
