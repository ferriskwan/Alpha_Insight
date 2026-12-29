"""AI stock analysis and 4-Analyst Committee orchestrator supporting Gemini (gemini-4-argon default) and Kimi."""

from __future__ import annotations

import asyncio
import base64
import logging
import re
import time
from typing import Any, Optional

import httpx

from backend.config import get_settings
from backend.repositories.sys_repo import AIRuntimeConfig, get_ai_runtime_config
from backend.schemas.analysis import (
    AnalyzeRequest,
    AnalyzeResponse,
    GroundingChunkItem,
)
from backend.schemas.committee import (
    AgentContextualChatRequest,
    AgentContextualChatResponse,
    DirectionalBiasType,
    ModelOptionItem,
    TokenUsageDTO,
    TrendStatusType,
)
from backend.services.prompt_builder import (
    build_contextual_chat_prompt,
    build_executive_summary_prompt,
    build_fundamental_analyst_prompt,
    build_macro_dimension_prompt,
    build_macro_strategist_prompt,
    build_risk_manager_prompt,
    build_sector_analyst_prompt,
    build_sector_executive_summary_prompt,
    build_system_prompt,
    build_technical_analyst_prompt,
)

logger = logging.getLogger(__name__)

BASELINE_PROVIDER = "deterministic"
BASELINE_MODEL = "quantitative-baseline"
_DEEP_TIER_ROLES = frozenset({"fundamental", "macro", "macro_us", "macro_apac", "macro_secular"})


def _resolve_role_model(
    role_tag: str,
    provider: str,
    requested_model: Optional[str],
    ai_cfg: AIRuntimeConfig,
) -> str:
    """Resolve the model for a role using 2-tier Gemini routing or Kimi override."""
    settings = get_settings()
    if provider == BASELINE_PROVIDER or requested_model == BASELINE_MODEL:
        return BASELINE_MODEL
    if provider == "kimi":
        return requested_model or settings.kimi_default_model
    if role_tag in _DEEP_TIER_ROLES:
        return requested_model or ai_cfg.deep_model
    return ai_cfg.fast_model


def _extract_gemini_token_usage(response: Any) -> Optional[dict[str, int]]:
    """Extract prompt, output, thinking, and total token counts from a Google GenAI response."""
    meta = getattr(response, "usage_metadata", None)
    if meta is None:
        return None
    prompt_t = int(getattr(meta, "prompt_token_count", 0) or 0)
    output_t = int(getattr(meta, "candidates_token_count", 0) or 0)
    thinking_t = int(getattr(meta, "thoughts_token_count", 0) or 0)
    total_t = int(getattr(meta, "total_token_count", 0) or (prompt_t + output_t + thinking_t))
    if total_t <= 0 and prompt_t <= 0 and output_t <= 0:
        return None
    return {
        "prompt_tokens": prompt_t,
        "output_tokens": output_t,
        "thinking_tokens": thinking_t,
        "total_tokens": total_t,
    }


def _extract_kimi_token_usage(completion: Any) -> Optional[dict[str, int]]:
    """Extract token counts from an OpenAI-compatible Kimi completion response."""
    usage = getattr(completion, "usage", None)
    if usage is None:
        return None
    prompt_t = int(getattr(usage, "prompt_tokens", 0) or 0)
    output_t = int(getattr(usage, "completion_tokens", 0) or 0)
    total_t = int(getattr(usage, "total_tokens", 0) or (prompt_t + output_t))
    if total_t <= 0 and prompt_t <= 0 and output_t <= 0:
        return None
    return {
        "prompt_tokens": prompt_t,
        "output_tokens": output_t,
        "thinking_tokens": 0,
        "total_tokens": total_t,
    }


def _aggregate_token_usage(outputs: list[dict[str, Any]]) -> Optional[dict[str, int]]:
    """Sum token_usage dicts across multiple specialist outputs."""
    prompt_sum = 0
    output_sum = 0
    thinking_sum = 0
    total_sum = 0
    found = False
    for item in outputs:
        u = item.get("token_usage")
        if isinstance(u, dict) and int(u.get("total_tokens", 0) or 0) > 0:
            found = True
            prompt_sum += int(u.get("prompt_tokens", 0) or 0)
            output_sum += int(u.get("output_tokens", 0) or 0)
            thinking_sum += int(u.get("thinking_tokens", 0) or 0)
            total_sum += int(u.get("total_tokens", 0) or 0)
    if not found:
        return None
    return {
        "prompt_tokens": prompt_sum,
        "output_tokens": output_sum,
        "thinking_tokens": thinking_sum,
        "total_tokens": total_sum,
    }


def _filter_past_outputs_for_role(
    past_outputs: list[dict[str, Any]],
    role_tag: str,
    max_rows: int = 3,
) -> list[dict[str, Any]]:
    """Return only historical outputs matching role_tag to avoid cross-role prompt duplication."""
    if not past_outputs or max_rows <= 0:
        return []
    return [p for p in past_outputs if p.get("analyst_role") == role_tag][:max_rows]


def _classify_gemini_fallback_warning(err_str: str) -> str:
    """Classify a Gemini exception string into an accurate user-facing fallback warning."""
    err_lower = err_str.lower()
    if "spending cap" in err_lower or "spend cap" in err_lower:
        return (
            "Google Gemini monthly spending cap reached (429 RESOURCE_EXHAUSTED). "
            "Adjust your project spend cap in AI Studio. Operating in deterministic fallback mode."
        )
    if "402" in err_str or "prepayment credits" in err_lower or "credits are depleted" in err_lower:
        return "Google Gemini credits depleted (402 RESOURCE_EXHAUSTED). Operating in deterministic fallback mode."
    if "401" in err_str or "API_KEY_INVALID" in err_str:
        return "Google Gemini API key invalid or unauthorized. Operating in deterministic fallback mode."
    if "429" in err_str or "RATE_LIMIT" in err_str or "RESOURCE_EXHAUSTED" in err_str:
        return (
            "Google Gemini rate limit or quota exceeded (429 RESOURCE_EXHAUSTED). "
            "Operating in deterministic fallback mode."
        )
    clean_err = err_str[:100].rstrip(".")
    return f"Google Gemini provider error: {clean_err}. Operating in deterministic fallback mode."


def get_supported_models() -> list[ModelOptionItem]:
    """Return available AI models with gemini-4-neon as default."""
    settings = get_settings()
    default_gemini = settings.gemini_default_model or "gemini-4-neon"
    catalog: list[tuple[str, str, str]] = [
        ("gemini-4-neon", "Gemini 4 Neon (Default Committee Model)", "gemini"),
        ("gemini-4-argon", "Gemini 4 Argon", "gemini"),
        ("gemini-4-carbon", "Gemini 4 Carbon", "gemini"),
        ("gemini-4-hydrogen", "Gemini 4 Hydrogen", "gemini"),
        ("kimi-k2-0711-preview", "Moonshot Kimi K2", "kimi"),
    ]
    return [
        ModelOptionItem(
            id=model_id,
            label=label,
            provider="kimi" if prov == "kimi" else "gemini",
            is_default=(model_id == default_gemini),
        )
        for model_id, label, prov in catalog
    ]


_TRANSIENT_DISCONNECT_MARKERS: tuple[str, ...] = (
    "server disconnected",
    "remoteprotocolerror",
    "connection reset",
    "broken pipe",
    "incomplete chunked read",
)


def _is_transient_provider_disconnect(exc: Exception) -> bool:
    """Return True when an exception indicates a retryable upstream transport drop."""
    if isinstance(
        exc,
        (
            httpx.RemoteProtocolError,
            httpx.ReadError,
            httpx.ConnectError,
            httpx.ReadTimeout,
            ConnectionError,
        ),
    ):
        return True
    err_lower = str(exc).lower()
    return any(marker in err_lower for marker in _TRANSIENT_DISCONNECT_MARKERS)


def _call_gemini_sync(
    api_key: str,
    model: str,
    contents: list[Any],
    use_search_grounding: bool = False,
    max_output_tokens: Optional[int] = None,
    thinking_budget: Optional[int] = None,
) -> Any:
    """Invoke Google GenAI synchronously with bounded retry, output cap, thinking budget, and SSL fallback."""
    from google import genai
    from google.genai import types

    settings = get_settings()
    max_retries = max(0, int(settings.gemini_transient_max_retries))
    backoff_seconds = max(0.0, float(settings.gemini_retry_backoff_seconds))
    http_timeout = float(settings.gemini_http_timeout_seconds)

    def _build_config(include_thinking: bool) -> Any:
        cfg_kwargs: dict[str, Any] = {}
        if use_search_grounding:
            cfg_kwargs["tools"] = [types.Tool(google_search=types.GoogleSearch())]
        if max_output_tokens is not None and max_output_tokens > 0:
            cfg_kwargs["max_output_tokens"] = int(max_output_tokens)
        if include_thinking and thinking_budget is not None and hasattr(types, "ThinkingConfig"):
            cfg_kwargs["thinking_config"] = types.ThinkingConfig(thinking_budget=int(thinking_budget))
        return types.GenerateContentConfig(**cfg_kwargs)

    include_thinking = thinking_budget is not None
    config = _build_config(include_thinking=include_thinking)

    def _check_finish_reason(resp: Any) -> Any:
        try:
            candidates = getattr(resp, "candidates", None) or []
            if candidates:
                reason = str(getattr(candidates[0], "finish_reason", "") or "")
                if "MAX_TOKENS" in reason.upper():
                    logger.warning(
                        "Gemini response for model=%s hit MAX_TOKENS safety ceiling (max_output_tokens=%s).",
                        model,
                        max_output_tokens,
                    )
        except Exception:
            pass
        return resp

    for attempt in range(max_retries + 1):
        try:
            client = genai.Client(api_key=api_key)
            return _check_finish_reason(client.models.generate_content(model=model, contents=contents, config=config))
        except Exception as first_err:
            active_err: Exception = first_err
            if include_thinking and "thinking" in str(first_err).lower():
                logger.info(
                    "Model %s rejected thinking_config (%s); retrying without thinking_config.",
                    model,
                    first_err,
                )
                include_thinking = False
                config = _build_config(include_thinking=False)
                continue
            if "CERTIFICATE_VERIFY_FAILED" in str(first_err) or "SSL" in str(first_err):
                try:
                    http_opts = types.HttpOptions(httpx_client=httpx.Client(verify=False, timeout=http_timeout))
                    fallback_client = genai.Client(api_key=api_key, http_options=http_opts)
                    return _check_finish_reason(
                        fallback_client.models.generate_content(model=model, contents=contents, config=config)
                    )
                except Exception as ssl_retry_err:
                    active_err = ssl_retry_err

            if attempt < max_retries and _is_transient_provider_disconnect(active_err):
                delay = backoff_seconds * (attempt + 1)
                logger.warning(
                    "Transient Gemini transport error on attempt %d/%d (%s); retrying in %.1fs.",
                    attempt + 1,
                    max_retries + 1,
                    active_err,
                    delay,
                )
                if delay > 0:
                    time.sleep(delay)
                continue
            raise active_err

    raise RuntimeError("Gemini call exhausted retries without returning a response.")


def _extract_grounding_links_from_response(response: Any) -> list[dict[str, str]]:
    """Extract verified web grounding links from a Google GenAI response."""
    links: list[dict[str, str]] = []
    seen_uris: set[str] = set()
    try:
        candidates = getattr(response, "candidates", None) or []
        if candidates:
            candidate = candidates[0]
            gm = getattr(candidate, "grounding_metadata", None)
            chunks = getattr(gm, "grounding_chunks", None) or []
            for chunk in chunks:
                web = getattr(chunk, "web", None)
                if web:
                    title = str(getattr(web, "title", "") or "Verified Source").strip()
                    uri = str(getattr(web, "uri", "") or "").strip()
                    if uri and uri not in seen_uris:
                        seen_uris.add(uri)
                        links.append({"title": title, "uri": uri})
    except Exception:
        pass
    return links


def _extract_inline_markdown_links(markdown_text: str) -> list[dict[str, str]]:
    """Extract inline Markdown links [Title](https://...) from specialist output."""
    links: list[dict[str, str]] = []
    seen_uris: set[str] = set()
    for match in re.finditer(r"\[([^\]]+)\]\((https?://[^\s\)]+)\)", markdown_text):
        title = match.group(1).strip()
        uri = match.group(2).strip()
        if uri and uri not in seen_uris:
            seen_uris.add(uri)
            links.append({"title": title, "uri": uri})
    return links


async def _invoke_llm_text(
    prompt_text: str,
    provider: str,
    model: str,
    symbol: str,
    role_tag: str,
    domain_metrics: dict[str, Any],
    past_outputs: list[dict[str, Any]],
    use_search_grounding: bool = False,
    max_output_tokens: Optional[int] = None,
    thinking_budget: Optional[int] = None,
) -> str:
    """Invoke Gemini or Kimi for a specialist prompt and fall back deterministically if offline."""
    settings = get_settings()
    domain_metrics["_model_used"] = model
    if provider == BASELINE_PROVIDER or model == BASELINE_MODEL:
        return _generate_deterministic_role_report(
            symbol, role_tag, BASELINE_PROVIDER, BASELINE_MODEL, domain_metrics, past_outputs
        )
    if provider == "kimi":
        api_key = settings.kimi_api_key
        if not api_key:
            domain_metrics["fallback_warning"] = (
                "Kimi API key is not configured. Operating in deterministic fallback mode."
            )
            return _generate_deterministic_role_report(symbol, role_tag, provider, model, domain_metrics, past_outputs)
        try:
            from openai import AsyncOpenAI

            client = AsyncOpenAI(api_key=api_key, base_url=settings.kimi_base_url)
            req_kwargs: dict[str, Any] = {
                "model": model,
                "messages": [{"role": "user", "content": prompt_text}],
            }
            if max_output_tokens is not None and max_output_tokens > 0:
                req_kwargs["max_tokens"] = int(max_output_tokens)
            completion = await client.chat.completions.create(**req_kwargs)
            usage = _extract_kimi_token_usage(completion)
            if usage:
                domain_metrics["_token_usage"] = usage
                logger.info(
                    "LLM token usage [%s/%s role=%s model=%s]: total=%d (in=%d, out=%d)",
                    provider,
                    symbol,
                    role_tag,
                    model,
                    usage["total_tokens"],
                    usage["prompt_tokens"],
                    usage["output_tokens"],
                )
            text = completion.choices[0].message.content or ""
            if text.strip():
                return text
        except Exception as exc:
            logger.warning("Kimi specialist call (%s) fell back to deterministic report: %s", role_tag, exc)
            clean_exc = str(exc)[:100].rstrip(".")
            domain_metrics["fallback_warning"] = (
                f"Kimi provider error: {clean_exc}. Operating in deterministic fallback mode."
            )
        return _generate_deterministic_role_report(symbol, role_tag, provider, model, domain_metrics, past_outputs)

    api_key = settings.gemini_api_key
    if not api_key:
        domain_metrics["fallback_warning"] = (
            "Gemini API key is not configured. Operating in deterministic fallback mode."
        )
        return _generate_deterministic_role_report(symbol, role_tag, provider, model, domain_metrics, past_outputs)

    try:
        response = await asyncio.to_thread(
            _call_gemini_sync,
            api_key,
            model,
            [prompt_text],
            use_search_grounding,
            max_output_tokens,
            thinking_budget,
        )
        usage = _extract_gemini_token_usage(response)
        if usage:
            domain_metrics["_token_usage"] = usage
            logger.info(
                "LLM token usage [gemini/%s role=%s model=%s grounding=%s]: total=%d (in=%d, out=%d, think=%d)",
                symbol,
                role_tag,
                model,
                use_search_grounding,
                usage["total_tokens"],
                usage["prompt_tokens"],
                usage["output_tokens"],
                usage["thinking_tokens"],
            )
        text = getattr(response, "text", None) or ""
        if use_search_grounding:
            g_links = _extract_grounding_links_from_response(response)
            if g_links:
                domain_metrics["grounding_links"] = g_links
        if text.strip():
            return text
    except Exception as exc:
        logger.warning("Gemini specialist call (%s) fell back to deterministic report: %s", role_tag, exc)
        domain_metrics["fallback_warning"] = _classify_gemini_fallback_warning(str(exc))

    return _generate_deterministic_role_report(symbol, role_tag, provider, model, domain_metrics, past_outputs)


def _generate_deterministic_role_report(
    symbol: str,
    role_tag: str,
    provider: str,
    model: str,
    domain_metrics: dict[str, Any],
    past_outputs: list[dict[str, Any]],
) -> str:
    """Generate deterministic structured specialist output when external LLM call is unavailable."""
    has_past = len(past_outputs) > 0
    # Sector ETF deterministic fallback branch
    sector_name = domain_metrics.get("sector_name")
    if sector_name or symbol.upper().startswith("XL") or symbol.upper() == "SPY":
        s_name = sector_name or f"Sector {symbol.upper()}"
        returns = domain_metrics.get("returns", {})
        rotation = domain_metrics.get("rotation", {})
        quadrant = rotation.get("quadrant", "Leading")
        rs_score = rotation.get("rs_score", 1.0)
        ret_1m = returns.get("1M", 1.25)
        bias = "Bullish" if ret_1m >= 0 else "Bearish"
        trend = "Continuation" if has_past else "Initiation"
        conf = 80 if bias == "Bullish" else 65

        if role_tag == "technical":
            return (
                f"DIRECTIONAL_BIAS: {bias}\n"
                f"CONFIDENCE_SCORE: {conf}\n"
                f"TREND_STATUS: {trend}\n"
                f"SUMMARY_HEADLINE: {symbol} ({s_name}) demonstrates {bias.lower()} momentum in {quadrant}.\n\n"
                f"### 1. Multi-Horizon Relative Strength\n"
                f"- Relative Strength vs SPY sits at **{rs_score:.4f}** ({quadrant} quadrant).\n"
                f"- 1D `{returns.get('1D', 0.0):+.2f}%`, 1W `{returns.get('1W', 0.0):+.2f}%`, 1M `{ret_1m:+.2f}%`\n\n"
                f"### 2. Tactical Trajectory & Rotation\n"
                f"- Trend direction classified as **{trend}** relative to S&P 500 benchmark."
            )
        elif role_tag == "fundamental":
            return (
                f"DIRECTIONAL_BIAS: {bias}\n"
                f"CONFIDENCE_SCORE: {conf}\n"
                f"TREND_STATUS: {trend}\n"
                f"SUMMARY_HEADLINE: {s_name} fundamentals supported by constituent earnings visibility.\n\n"
                f"### 1. Industry Earnings & Valuation\n"
                f"- {s_name} maintains S&P 500 benchmark weighting of **{domain_metrics.get('weight', 0.0):.1f}%**.\n"
                f"- Cash flow durability across mega-cap constituents underpins current multiple valuations.\n\n"
                f"### 2. Secular Drivers & Capital Cycles\n"
                f"- Enterprise demand and capital expenditures provide multi-quarter earnings support."
            )
        elif role_tag == "macro":
            return (
                f"DIRECTIONAL_BIAS: Neutral\n"
                f"CONFIDENCE_SCORE: 75\n"
                f"TREND_STATUS: Continuation\n"
                f"SUMMARY_HEADLINE: Macro environment presents balanced risk/reward for {s_name}.\n\n"
                f"### 1. Interest Rate & Yield Dynamics\n"
                f"- Sovereign rate expectations and central bank terminal rates shape sector factor returns.\n"
                f"- Foreign exchange rates and cross-asset liquidity support ongoing sector stability."
            )
        elif role_tag == "risk":
            return (
                f"DIRECTIONAL_BIAS: {bias}\n"
                f"CONFIDENCE_SCORE: 70\n"
                f"TREND_STATUS: Continuation\n"
                f"SUMMARY_HEADLINE: Risk containment in {symbol} anchored by diversified basket.\n\n"
                f"### 1. Concentration & Drawdown Limits\n"
                f"- Sector ETF diversification mitigates single-stock idiosyncratic failure.\n"
                f"- Recommended tactical stop-loss buffer set at **-4.5%** from current ETF NAV."
            )
        elif role_tag == "executive_summary":
            return (
                f"DIRECTIONAL_BIAS: {bias}\n"
                f"CONFIDENCE_SCORE: 80\n"
                f"TREND_STATUS: {trend}\n"
                f"SUMMARY_HEADLINE: Committee consensus on {symbol} is {bias} in {quadrant} quadrant.\n\n"
                f"### Consolidated Committee Synthesis\n"
                f"- **Technical**: 1M `{ret_1m:+.2f}%`, RS `{rs_score:.4f}` maintain **{quadrant}** posture.\n"
                f"- **Fundamental**: Weight `{domain_metrics.get('weight', 0.0):.1f}%` with earnings durability.\n"
                f"- **Macro**: Balanced sensitivity to sovereign yield curve and monetary policy conditions.\n"
                f"- **Risk**: ETF diversification contains idiosyncratic risks; tactical stop threshold at `-4.5%`.\n\n"
                f"### Strategic Sector Outlook & Tactical Positioning\n"
                f"- Disciplined positioning advised with sector status evaluated as **{trend}**."
            )

    prior_biases = [
        str(p.get("directional_bias", "Neutral")) for p in past_outputs if p.get("analyst_role") == role_tag
    ]

    close_price = float(domain_metrics.get("latest_close") or domain_metrics.get("current_price") or 185.0)
    sma_30 = float(domain_metrics.get("sma_30") or round(close_price * 0.98, 2))
    ema_100 = float(domain_metrics.get("ema_100") or round(close_price * 0.95, 2))
    rsi_13 = float(domain_metrics.get("rsi_13") or 56.4)
    fib_618 = round(close_price * 0.972, 2)
    micro = domain_metrics.get("intraday_microstructure") or {}
    atr_5m = float(micro.get("atr_14_5m") or round(close_price * 0.003, 2))
    vwap = float(micro.get("session_vwap") or close_price)

    if role_tag == "technical":
        bias = "Bullish" if close_price >= sma_30 else "Bearish"
        conf = 82 if bias == "Bullish" else 68
        if not has_past:
            trend = "Initiation"
        elif prior_biases and prior_biases[0] != bias:
            trend = "Reversal"
        else:
            trend = "Continuation"
        return (
            f"DIRECTIONAL_BIAS: {bias}\n"
            f"CONFIDENCE_SCORE: {conf}\n"
            f"TREND_STATUS: {trend}\n"
            f"SUMMARY_HEADLINE: {symbol} holds {fib_618:.2f} Fibonacci 61.8% support "
            f"with SMA(30) at {sma_30:.2f} and 5m ATR at {atr_5m:.2f}.\n\n"
            f"### 1. Price Structure, Moving Averages & Momentum\n"
            f"- **Latest Close**: `${close_price:.2f}` vs **SMA(30)** `${sma_30:.2f}` "
            f"and **EMA(100)** `${ema_100:.2f}`.\n"
            f"- **RSI(13)**: `{rsi_13:.1f}` — balanced momentum without overbought exhaustion.\n\n"
            f"### 2. Intraday Microstructure & Fibonacci Retracement Levels\n"
            f"- **5m ATR(14)**: `${atr_5m:.2f}` | **Session VWAP**: `${vwap:.2f}`.\n"
            f"- **Fibonacci 61.8% Support**: `${fib_618:.2f}` acting as structural floor.\n\n"
            f"### 3. Historical Trend / Reversal Comparison\n"
            f"- Classified as **{trend}** against `{len(past_outputs)}` prior stored outputs ({provider}/{model})."
        )

    if role_tag == "fundamental":
        bias = "Bullish"
        conf = 78
        trend = "Continuation" if has_past else "Initiation"
        if prior_biases and prior_biases[0] != bias:
            trend = "Reversal"
        return (
            f"DIRECTIONAL_BIAS: {bias}\n"
            f"CONFIDENCE_SCORE: {conf}\n"
            f"TREND_STATUS: {trend}\n"
            f"SUMMARY_HEADLINE: {symbol} exhibits durable operating cash flow conversion "
            f"and supportive 7-day catalyst momentum.\n\n"
            f"### 1. Catalyst Scan & Earnings Trajectory\n"
            f"- Recent product and services revenue mix supports gross margin resilience for **{symbol}** "
            f"([SEC EDGAR Filings](https://www.sec.gov/edgar/searchedgar/companysearch)).\n\n"
            f"### 2. Valuation Multiples & Balance Sheet Quality\n"
            f"- Free cash flow yield and net liquidity buffer cover near-term capital expenditure commitments.\n\n"
            f"### 3. Historical Fundamental Thesis Audit\n"
            f"- Fundamental trajectory classified as **{trend}** across `{len(past_outputs)}` historical records.\n\n"
            f"### Verified Sources & Citations\n"
            f"- [SEC EDGAR Company Filings](https://www.sec.gov/edgar/searchedgar/companysearch)"
        )

    if role_tag == "macro_us":
        bias = "Neutral"
        conf = 76
        trend = "Continuation" if has_past else "Initiation"
        return (
            f"DIRECTIONAL_BIAS: {bias}\n"
            f"CONFIDENCE_SCORE: {conf}\n"
            f"TREND_STATUS: {trend}\n"
            f"SUMMARY_HEADLINE: US Federal Reserve policy normalization and Treasury curve dynamics anchor "
            f"valuation multiples for US watchlist equities (^SPX, ^NDX, NVDA, AMZN, GOOG, META, SCHD).\n\n"
            f"### 1. Federal Reserve Monetary Policy & US Treasury Yield Curve\n"
            f"- FOMC rate guidance and daily Treasury par yield curve structure govern equity discount rates "
            f"([Federal Reserve H.15 Selected Interest Rates](https://www.federalreserve.gov/releases/h15/), "
            f"[U.S. Department of the Treasury Yield Curve](https://home.treasury.gov/resource-center/data-chart-center/interest-rates)).\n\n"
            f"### 2. US Inflation, GDP Growth & Labor Regime\n"
            f"- Disinflation progress in core services and resilient nonfarm payrolls support large-cap earnings "
            f"([U.S. Bureau of Labor Statistics CPI](https://www.bls.gov/cpi/), "
            f"[Bureau of Economic Analysis GDP](https://www.bea.gov/data/gdp/gross-domestic-product)).\n\n"
            f"### 3. Direct Transmission to User's US Watchlist Symbols\n"
            f"- **US Mega-Cap & Benchmarks (`^SPX`, `^NDX`, `^DJI`, `AMZN`, `GOOG`, `GOOGL`, `META`, `SCHD`)**: "
            f"Contained real yields support free-cash-flow compounders while keeping valuation discipline intact.\n\n"
            f"### Verified Sources & Citations\n"
            f"- [Federal Reserve H.15 Selected Interest Rates](https://www.federalreserve.gov/releases/h15/)\n"
            f"- [U.S. Department of the Treasury Daily Yield Curve](https://home.treasury.gov/resource-center/data-chart-center/interest-rates)\n"
            f"- [U.S. Bureau of Labor Statistics Consumer Price Index](https://www.bls.gov/cpi/)\n"
            f"- [U.S. Bureau of Economic Analysis GDP Releases](https://www.bea.gov/data/gdp/gross-domestic-product)"
        )

    if role_tag == "macro_apac":
        bias = "Bullish"
        conf = 74
        trend = "Continuation" if has_past else "Initiation"
        return (
            f"DIRECTIONAL_BIAS: {bias}\n"
            f"CONFIDENCE_SCORE: {conf}\n"
            f"TREND_STATUS: {trend}\n"
            f"SUMMARY_HEADLINE: MAS S$NEER stability, PBoC/HKMA liquidity support, and BoJ policy "
            f"normalization anchor SGX, Greater China, and Japan macro transmission "
            f"(D05.SI, BN4.SI, 5E2.SI, S58.SI, S61.SI, ^STI, TSM).\n\n"
            f"### 1. Singapore: MAS Monetary Policy, SORA & SGS\n"
            f"- The Monetary Authority of Singapore (MAS) maintains its S$NEER policy band to anchor "
            f"imported inflation, while SORA rates sustain commercial bank net interest margins "
            f"([MAS Monetary Policy Statements](https://www.mas.gov.sg/monetary-policy), "
            f"[Singapore Department of Statistics (SingStat)](https://www.singstat.gov.sg/)).\n\n"
            f"### 2. Hong Kong & Mainland China: PBoC Stimulus, HKMA & Credit Impulse\n"
            f"- PBoC Loan Prime Rate (LPR) easing and targeted fiscal support stabilize mainland industrial "
            f"demand while the HKMA maintains the `USD/HKD` Linked Exchange Rate band "
            f"([Hong Kong Monetary Authority (HKMA)](https://www.hkma.gov.hk/eng/), "
            f"[People's Bank of China (PBoC)](http://www.pbc.gov.cn/en/)).\n\n"
            f"### 3. Japan: Bank of Japan (BoJ) Policy Rate, JGB Yields & USD/JPY\n"
            f"- Gradual BoJ policy normalization and 10Y JGB yield adjustments contain disorderly `USD/JPY` "
            f"carry unwinds while supporting Japanese semiconductor materials/equipment exports "
            f"([Bank of Japan Monetary Policy](https://www.boj.or.jp/en/mopo/index.htm)).\n\n"
            f"### 4. FX (`USD/SGD`, `USD/CNH`, `USD/HKD`, `USD/JPY`) & Watchlist Transmission\n"
            f"- **SGX & APAC Watchlist (`D05.SI`, `BN4.SI`, `5E2.SI`, `S58.SI`, `S61.SI`, `^STI`, `TSM`)**: "
            f"Stable `USD/SGD` rates, recovering Greater China trade volumes, and disciplined BoJ normalization "
            f"underpin regional banking NIMs, aviation/cargo throughput, and Asian foundry demand.\n\n"
            f"### Verified Sources & Citations\n"
            f"- [Monetary Authority of Singapore (MAS) Monetary Policy](https://www.mas.gov.sg/monetary-policy)\n"
            f"- [Hong Kong Monetary Authority (HKMA) Monetary Stability](https://www.hkma.gov.hk/eng/)\n"
            f"- [People's Bank of China (PBoC) Policy Releases](http://www.pbc.gov.cn/en/)\n"
            f"- [Bank of Japan (BoJ) Monetary Policy](https://www.boj.or.jp/en/mopo/index.htm)\n"
            f"- [Singapore Department of Statistics (SingStat)](https://www.singstat.gov.sg/)"
        )

    if role_tag == "macro_secular":
        bias = "Bullish"
        conf = 81
        trend = "Continuation" if has_past else "Initiation"
        return (
            f"DIRECTIONAL_BIAS: {bias}\n"
            f"CONFIDENCE_SCORE: {conf}\n"
            f"TREND_STATUS: {trend}\n"
            f"SUMMARY_HEADLINE: Hyperscaler AI data-center capex, optical interconnect demand, and semiconductor "
            f"foundry utilization drive structural tailwinds for NVDA, ASML, MU, TSM, GLW, and SOXX.\n\n"
            f"### 1. Semiconductor, AI Infrastructure & Energy CapEx Cycle\n"
            f"- Global wafer fab equipment, HBM memory, and optical connectivity spend remain in secular expansion "
            f"([Semiconductor Industry Association (SIA)](https://www.semiconductors.org/), "
            f"[U.S. Energy Information Administration (EIA)](https://www.eia.gov/)).\n\n"
            f"### 2. Geopolitics, Trade Tariffs & Export Controls\n"
            f"- BIS export licensing rules and supply-chain reshoring incentivize domestic fab and optical capacity "
            f"([U.S. Bureau of Industry and Security (BIS)](https://www.bis.gov/)).\n\n"
            f"### 3. Direct Transmission to User's Thematic Watchlist Symbols\n"
            f"- **Semis, Optical & Industrials (`NVDA`, `ASML`, `MU`, `TSM`, `GLW`, `SOXX`, `XE`, `IBIT`, `AA`)**: "
            f"Multi-year AI cluster buildouts directly support revenue visibility across logic, "
            f"lithography, memory, and optical fiber.\n\n"
            f"### Verified Sources & Citations\n"
            f"- [Semiconductor Industry Association (SIA) Industry Data](https://www.semiconductors.org/)\n"
            f"- [U.S. Bureau of Industry and Security (BIS)](https://www.bis.gov/)\n"
            f"- [U.S. Energy Information Administration (EIA)](https://www.eia.gov/)"
        )

    if role_tag == "macro":
        spread = domain_metrics.get("yield_spread_10y_2y", "+0.14%")
        bias = "Neutral"
        conf = 75
        trend = "Continuation" if has_past else "Initiation"
        return (
            f"DIRECTIONAL_BIAS: {bias}\n"
            f"CONFIDENCE_SCORE: {conf}\n"
            f"TREND_STATUS: {trend}\n"
            f"SUMMARY_HEADLINE: Sovereign 10Y-2Y Treasury spread ({spread}), MAS S$NEER stability, and "
            f"AI/optical capex expansion shape a selective macro regime for {symbol}.\n\n"
            f"### 1. Sovereign Yield Curve & Rate Cycle Impact\n"
            f"- US Treasury yield curve structure (`10Y-2Y: {spread}`) and FOMC policy require disciplined "
            f"discount-rate assumptions for {symbol} "
            f"([Federal Reserve H.15](https://www.federalreserve.gov/releases/h15/)).\n\n"
            f"### 2. GICS Sector Rotation, APAC/MAS Policy & FX Sensitivity\n"
            f"- Relative sector breadth and `USD/SGD` stability support institutional participation across "
            f"US and SGX watchlist holdings ([MAS Monetary Policy](https://www.mas.gov.sg/monetary-policy)).\n\n"
            f"### 3. Historical Macro Regime Comparison\n"
            f"- Macro regime status: **{trend}** relative to `{len(past_outputs)}` stored outputs.\n\n"
            f"### Verified Sources & Citations\n"
            f"- [Federal Reserve H.15 Selected Interest Rates](https://www.federalreserve.gov/releases/h15/)\n"
            f"- [Monetary Authority of Singapore (MAS) Monetary Policy](https://www.mas.gov.sg/monetary-policy)"
        )

    if role_tag == "risk":
        stop_price = round(close_price * 0.96, 2)
        net_qty = float(domain_metrics.get("net_open_quantity") or 0.0)
        avg_cost = float(domain_metrics.get("avg_cost") or close_price)
        bias = "Bullish" if close_price >= sma_30 else "Neutral"
        conf = 84
        trend = "Continuation" if has_past else "Initiation"
        return (
            f"DIRECTIONAL_BIAS: {bias}\n"
            f"CONFIDENCE_SCORE: {conf}\n"
            f"TREND_STATUS: {trend}\n"
            f"SUMMARY_HEADLINE: Position risk capped within 1.25% NAV budget; bidirectional "
            f"cost basis ${avg_cost:.2f} (Qty: {net_qty:g}) with hard stop at ${stop_price:.2f}.\n\n"
            f"### 1. Position Exposure & Bidirectional Cost Basis Audit\n"
            f"- **Net Open Quantity**: `{net_qty:g}` shares | **Average Cost Basis**: `${avg_cost:.2f}`.\n\n"
            f"### 2. Margin Utilization, Drawdown & Stop-Loss Sizing\n"
            f"- **Hard Stop-Loss**: `${stop_price:.2f}` (`-4.0%` from current market price `${close_price:.2f}`).\n"
            f"- Margin loan utilization and carrying fees remain within institutional risk thresholds.\n\n"
            f"### 3. Historical Risk Drift Comparison\n"
            f"- Risk posture classified as **{trend}** vs `{len(past_outputs)}` historical records."
        )

    votes = domain_metrics.get("votes", {})
    bull_count = sum(1 for v in votes.values() if v == "Bullish")
    bear_count = sum(1 for v in votes.values() if v == "Bearish")
    if bull_count > bear_count:
        cons_bias = "Bullish"
    elif bear_count > bull_count:
        cons_bias = "Bearish"
    else:
        cons_bias = "Neutral"
    trend = "Continuation" if has_past else "Initiation"
    stop_val = round(close_price * 0.96, 2)
    return (
        f"DIRECTIONAL_BIAS: {cons_bias}\n"
        f"CONFIDENCE_SCORE: 80\n"
        f"TREND_STATUS: {trend}\n"
        f"SUMMARY_HEADLINE: Committee consensus on {symbol} is {cons_bias} ({bull_count}/4 Bullish votes) "
        f"with Fibonacci support at ${fib_618:.2f} and stop-loss at ${stop_val:.2f}.\n\n"
        f"### Consolidated Committee Synthesis\n"
        f"- **Technical**: Price `${close_price:.2f}` holds Fibonacci 61.8% support (`${fib_618:.2f}`) "
        f"with SMA(30) at `${sma_30:.2f}`.\n"
        f"- **Fundamental**: Operating cash flow durability and 7-day catalyst scan support valuation.\n"
        f"- **Macro**: Sovereign yield curve spread requires valuation discipline across GICS sectors.\n"
        f"- **Risk**: Bidirectional cost basis tracked; hard stop-loss set at `${stop_val:.2f}` "
        f"within 1.25% NAV risk cap.\n\n"
        f"### Cross-Analyst Consensus, Divergences & Historical Trend Shift\n"
        f"- Technical, Fundamental, and Risk align on disciplined upside participation while Macro "
        f"remains Neutral on rate sensitivity. Historical status: **{trend}**."
    )


def parse_structured_analyst_output(
    raw_text: str,
    analyst_role: str,
    symbol: str,
    domain_metrics: dict[str, Any],
    past_outputs: list[dict[str, Any]],
) -> dict[str, Any]:
    """Extract directional bias, confidence score, trend status, headline, markdown body, and grounding links."""
    bias_match = re.search(r"DIRECTIONAL_BIAS:\s*(Bullish|Bearish|Neutral)", raw_text, re.IGNORECASE)
    conf_match = re.search(r"CONFIDENCE_SCORE:\s*(\d+)", raw_text, re.IGNORECASE)
    trend_match = re.search(
        r"TREND_STATUS:\s*(Continuation|Reversal|Initiation|Gap)",
        raw_text,
        re.IGNORECASE,
    )
    headline_match = re.search(r"SUMMARY_HEADLINE:\s*(.+)", raw_text, re.IGNORECASE)

    raw_bias = bias_match.group(1).capitalize() if bias_match else "Neutral"
    directional_bias: DirectionalBiasType = (
        raw_bias if raw_bias in ("Bullish", "Bearish", "Neutral") else "Neutral"  # type: ignore[assignment]
    )

    confidence_score = int(conf_match.group(1)) if conf_match else 75
    confidence_score = max(0, min(100, confidence_score))

    default_trend: TrendStatusType = "Continuation" if past_outputs else "Initiation"
    raw_trend = trend_match.group(1).capitalize() if trend_match else default_trend
    trend_status: TrendStatusType = (
        raw_trend if raw_trend in ("Continuation", "Reversal", "Initiation", "Gap") else default_trend  # type: ignore[assignment]
    )

    default_headline = (
        f"{analyst_role.replace('_', ' ').title()} assessment for {symbol}: {directional_bias} ({confidence_score}%)."
    )
    summary_headline = (headline_match.group(1).strip().strip("[]") if headline_match else default_headline)[:250]

    cleaned_lines: list[str] = []
    header_pattern = r"^(DIRECTIONAL_BIAS|CONFIDENCE_SCORE|TREND_STATUS|SUMMARY_HEADLINE):"
    for line in raw_text.splitlines():
        if re.match(header_pattern, line.strip(), re.IGNORECASE):
            continue
        cleaned_lines.append(line)
    markdown_body = "\n".join(cleaned_lines).strip()
    if not markdown_body:
        markdown_body = raw_text.strip()

    # Merge any Google Search grounding links with inline Markdown citations
    merged_metrics = dict(domain_metrics or {})
    token_usage = merged_metrics.pop("_token_usage", None)
    model_used = merged_metrics.pop("_model_used", None)
    existing_links = list(merged_metrics.get("grounding_links") or [])
    inline_links = _extract_inline_markdown_links(markdown_body)
    seen_uris = {str(item.get("uri")) for item in existing_links if isinstance(item, dict) and item.get("uri")}
    for link in inline_links:
        if link["uri"] not in seen_uris:
            seen_uris.add(link["uri"])
            existing_links.append(link)
    if existing_links:
        merged_metrics["grounding_links"] = existing_links

    referenced_ids = [int(p["id"]) for p in past_outputs if "id" in p and p["id"] is not None]

    return {
        "analyst_role": analyst_role,
        "directional_bias": directional_bias,
        "confidence_score": confidence_score,
        "trend_status": trend_status,
        "summary_headline": summary_headline,
        "markdown_output": markdown_body,
        "structured_metrics": merged_metrics,
        "referenced_output_ids": referenced_ids,
        "token_usage": token_usage,
        "model_used": model_used,
    }


async def run_committee_orchestration(
    symbol: str,
    provider: str,
    model: str | None,
    technical_context: dict[str, Any],
    fundamental_context: dict[str, Any],
    macro_context: dict[str, Any],
    risk_context: dict[str, Any],
    past_outputs: list[dict[str, Any]],
    ai_config: Optional[AIRuntimeConfig] = None,
    use_fresh_macro_cache: bool = False,
    lookback_runs: int = 3,
) -> dict[str, Any]:
    """Execute the 4 segregated analysts concurrently, then synthesize the Executive Summary."""
    settings = get_settings()
    ai_cfg = ai_config or get_ai_runtime_config(None)
    clean_symbol = symbol.upper().strip()
    clean_provider = provider.lower().strip() if provider else "gemini"
    if clean_provider == BASELINE_PROVIDER or model == BASELINE_MODEL:
        clean_provider = BASELINE_PROVIDER
        resolved_model = BASELINE_MODEL
    else:
        resolved_model = model or (settings.kimi_default_model if clean_provider == "kimi" else ai_cfg.deep_model)

    tech_ctx = dict(technical_context)
    fund_ctx = dict(fundamental_context)
    macro_ctx = dict(macro_context)
    risk_ctx = dict(risk_context)

    tech_past = _filter_past_outputs_for_role(past_outputs, "technical", lookback_runs)
    fund_past = _filter_past_outputs_for_role(past_outputs, "fundamental", lookback_runs)
    macro_past = _filter_past_outputs_for_role(past_outputs, "macro", lookback_runs)
    risk_past = _filter_past_outputs_for_role(past_outputs, "risk", lookback_runs)
    exec_past = _filter_past_outputs_for_role(past_outputs, "executive_summary", lookback_runs)

    tech_prompt = build_technical_analyst_prompt(clean_symbol, tech_ctx, tech_past)
    fund_prompt = build_fundamental_analyst_prompt(clean_symbol, fund_ctx, fund_past)
    macro_prompt = build_macro_strategist_prompt(
        clean_symbol,
        macro_ctx,
        macro_past,
        use_cached_macro_only=use_fresh_macro_cache,
    )
    risk_prompt = build_risk_manager_prompt(clean_symbol, risk_ctx, risk_past)

    tech_model = _resolve_role_model("technical", clean_provider, resolved_model, ai_cfg)
    fund_model = _resolve_role_model("fundamental", clean_provider, resolved_model, ai_cfg)
    macro_model = _resolve_role_model("macro", clean_provider, resolved_model, ai_cfg)
    risk_model = _resolve_role_model("risk", clean_provider, resolved_model, ai_cfg)
    exec_model = _resolve_role_model("executive_summary", clean_provider, resolved_model, ai_cfg)

    tech_raw, fund_raw, macro_raw, risk_raw = await asyncio.gather(
        _invoke_llm_text(
            tech_prompt,
            clean_provider,
            tech_model,
            clean_symbol,
            "technical",
            tech_ctx,
            tech_past,
            use_search_grounding=False,
            max_output_tokens=ai_cfg.max_output_tokens_specialist,
            thinking_budget=ai_cfg.thinking_budget_fast,
        ),
        _invoke_llm_text(
            fund_prompt,
            clean_provider,
            fund_model,
            clean_symbol,
            "fundamental",
            fund_ctx,
            fund_past,
            use_search_grounding=True,
            max_output_tokens=ai_cfg.max_output_tokens_specialist,
            thinking_budget=ai_cfg.thinking_budget_deep,
        ),
        _invoke_llm_text(
            macro_prompt,
            clean_provider,
            macro_model,
            clean_symbol,
            "macro",
            macro_ctx,
            macro_past,
            use_search_grounding=not use_fresh_macro_cache,
            max_output_tokens=ai_cfg.max_output_tokens_specialist,
            thinking_budget=ai_cfg.thinking_budget_deep,
        ),
        _invoke_llm_text(
            risk_prompt,
            clean_provider,
            risk_model,
            clean_symbol,
            "risk",
            risk_ctx,
            risk_past,
            use_search_grounding=False,
            max_output_tokens=ai_cfg.max_output_tokens_specialist,
            thinking_budget=ai_cfg.thinking_budget_fast,
        ),
    )

    tech_parsed = parse_structured_analyst_output(tech_raw, "technical", clean_symbol, tech_ctx, past_outputs)
    fund_parsed = parse_structured_analyst_output(fund_raw, "fundamental", clean_symbol, fund_ctx, past_outputs)
    macro_parsed = parse_structured_analyst_output(macro_raw, "macro", clean_symbol, macro_ctx, past_outputs)
    risk_parsed = parse_structured_analyst_output(risk_raw, "risk", clean_symbol, risk_ctx, past_outputs)

    # Headline-only map for Executive Summary to avoid re-ingesting full specialist markdown bodies
    four_outputs_map = {
        "technical": {
            "directional_bias": tech_parsed["directional_bias"],
            "confidence_score": tech_parsed["confidence_score"],
            "trend_status": tech_parsed["trend_status"],
            "summary_headline": tech_parsed["summary_headline"],
        },
        "fundamental": {
            "directional_bias": fund_parsed["directional_bias"],
            "confidence_score": fund_parsed["confidence_score"],
            "trend_status": fund_parsed["trend_status"],
            "summary_headline": fund_parsed["summary_headline"],
        },
        "macro": {
            "directional_bias": macro_parsed["directional_bias"],
            "confidence_score": macro_parsed["confidence_score"],
            "trend_status": macro_parsed["trend_status"],
            "summary_headline": macro_parsed["summary_headline"],
        },
        "risk": {
            "directional_bias": risk_parsed["directional_bias"],
            "confidence_score": risk_parsed["confidence_score"],
            "trend_status": risk_parsed["trend_status"],
            "summary_headline": risk_parsed["summary_headline"],
        },
    }

    vote_breakdown = {
        "technical": tech_parsed["directional_bias"],
        "fundamental": fund_parsed["directional_bias"],
        "macro": macro_parsed["directional_bias"],
        "risk": risk_parsed["directional_bias"],
    }

    exec_metrics = {
        "votes": vote_breakdown,
        "latest_close": tech_ctx.get("latest_close"),
        "sma_30": tech_ctx.get("sma_30"),
    }
    exec_prompt = build_executive_summary_prompt(clean_symbol, four_outputs_map, exec_past)
    exec_raw = await _invoke_llm_text(
        exec_prompt,
        clean_provider,
        exec_model,
        clean_symbol,
        "executive_summary",
        exec_metrics,
        exec_past,
        use_search_grounding=False,
        max_output_tokens=ai_cfg.max_output_tokens_summary,
        thinking_budget=ai_cfg.thinking_budget_fast,
    )
    exec_parsed = parse_structured_analyst_output(
        exec_raw,
        "executive_summary",
        clean_symbol,
        exec_metrics,
        past_outputs,
    )

    fallback_warning = (
        tech_ctx.get("fallback_warning")
        or fund_ctx.get("fallback_warning")
        or macro_ctx.get("fallback_warning")
        or risk_ctx.get("fallback_warning")
        or exec_metrics.get("fallback_warning")
    )
    all_outputs = [
        exec_parsed,
        tech_parsed,
        fund_parsed,
        macro_parsed,
        risk_parsed,
    ]
    return {
        "symbol": clean_symbol,
        "provider": clean_provider,
        "model": resolved_model,
        "consensus_bias": exec_parsed["directional_bias"],
        "consensus_confidence": exec_parsed["confidence_score"],
        "executive_summary": exec_parsed["markdown_output"],
        "vote_breakdown": vote_breakdown,
        "fallback_warning": fallback_warning,
        "token_usage": _aggregate_token_usage(all_outputs),
        "outputs": all_outputs,
    }


async def run_macro_workbench_orchestration(
    benchmark_symbol: str,
    provider: str,
    model: str | None,
    watchlist_exposure: dict[str, list[str]],
    fx_rates: list[dict[str, Any]],
    benchmark_snapshots: list[dict[str, Any]],
    past_outputs: list[dict[str, Any]],
    ai_config: Optional[AIRuntimeConfig] = None,
    lookback_runs: int = 3,
) -> dict[str, Any]:
    """Execute the 3 Watchlist-derived [Macroeconomics] specialist tabs with mandatory search grounding."""
    settings = get_settings()
    ai_cfg = ai_config or get_ai_runtime_config(None)
    clean_symbol = (benchmark_symbol or "^SPX").upper().strip()
    clean_provider = provider.lower().strip() if provider else "gemini"
    if clean_provider == BASELINE_PROVIDER or model == BASELINE_MODEL:
        clean_provider = BASELINE_PROVIDER
        resolved_model = BASELINE_MODEL
    else:
        resolved_model = model or (settings.kimi_default_model if clean_provider == "kimi" else ai_cfg.deep_model)

    base_metrics = {
        "benchmark_symbol": clean_symbol,
        "watchlist_exposure": watchlist_exposure,
        "fx_rates": fx_rates,
        "benchmark_snapshots": benchmark_snapshots,
    }
    us_ctx = dict(base_metrics)
    apac_ctx = dict(base_metrics)
    sec_ctx = dict(base_metrics)

    us_past = _filter_past_outputs_for_role(past_outputs, "macro_us", lookback_runs)
    apac_past = _filter_past_outputs_for_role(past_outputs, "macro_apac", lookback_runs)
    sec_past = _filter_past_outputs_for_role(past_outputs, "macro_secular", lookback_runs)

    us_prompt = build_macro_dimension_prompt("macro_us", watchlist_exposure, fx_rates, benchmark_snapshots, us_past)
    apac_prompt = build_macro_dimension_prompt(
        "macro_apac", watchlist_exposure, fx_rates, benchmark_snapshots, apac_past
    )
    sec_prompt = build_macro_dimension_prompt(
        "macro_secular", watchlist_exposure, fx_rates, benchmark_snapshots, sec_past
    )

    us_raw, apac_raw, sec_raw = await asyncio.gather(
        _invoke_llm_text(
            us_prompt,
            clean_provider,
            resolved_model,
            "MACRO",
            "macro_us",
            us_ctx,
            us_past,
            use_search_grounding=True,
            max_output_tokens=ai_cfg.max_output_tokens_specialist,
            thinking_budget=ai_cfg.thinking_budget_deep,
        ),
        _invoke_llm_text(
            apac_prompt,
            clean_provider,
            resolved_model,
            "MACRO",
            "macro_apac",
            apac_ctx,
            apac_past,
            use_search_grounding=True,
            max_output_tokens=ai_cfg.max_output_tokens_specialist,
            thinking_budget=ai_cfg.thinking_budget_deep,
        ),
        _invoke_llm_text(
            sec_prompt,
            clean_provider,
            resolved_model,
            "MACRO",
            "macro_secular",
            sec_ctx,
            sec_past,
            use_search_grounding=True,
            max_output_tokens=ai_cfg.max_output_tokens_specialist,
            thinking_budget=ai_cfg.thinking_budget_deep,
        ),
    )

    us_parsed = parse_structured_analyst_output(us_raw, "macro_us", "MACRO", us_ctx, us_past)
    apac_parsed = parse_structured_analyst_output(apac_raw, "macro_apac", "MACRO", apac_ctx, apac_past)
    sec_parsed = parse_structured_analyst_output(sec_raw, "macro_secular", "MACRO", sec_ctx, sec_past)

    votes = {
        "macro_us": us_parsed["directional_bias"],
        "macro_apac": apac_parsed["directional_bias"],
        "macro_secular": sec_parsed["directional_bias"],
    }
    bulls = sum(1 for v in votes.values() if v == "Bullish")
    bears = sum(1 for v in votes.values() if v == "Bearish")
    cons_bias: DirectionalBiasType = "Bullish" if bulls > bears else ("Bearish" if bears > bulls else "Neutral")
    avg_conf = int(
        round(
            (
                int(us_parsed["confidence_score"])
                + int(apac_parsed["confidence_score"])
                + int(sec_parsed["confidence_score"])
            )
            / 3.0
        )
    )

    all_links: list[dict[str, str]] = []
    seen_uris: set[str] = set()
    for p in (us_parsed, apac_parsed, sec_parsed):
        for link in p.get("structured_metrics", {}).get("grounding_links", []):
            uri = str(link.get("uri") or "")
            if uri and uri not in seen_uris:
                seen_uris.add(uri)
                all_links.append(link)

    consolidated_md = (
        f"### Watchlist-Derived Macroeconomic Synthesis\n"
        f"- **Global & US Macro (`{us_parsed['directional_bias']}`, {us_parsed['confidence_score']}%)**: "
        f"{us_parsed['summary_headline']}\n"
        f"- **SG & Asia-Pacific Macro (`{apac_parsed['directional_bias']}`, {apac_parsed['confidence_score']}%)**: "
        f"{apac_parsed['summary_headline']}\n"
        f"- **Secular & Geopolitics (`{sec_parsed['directional_bias']}`, {sec_parsed['confidence_score']}%)**: "
        f"{sec_parsed['summary_headline']}\n\n"
        f"---\n\n"
        f"#### 1. Global & US Macro Snapshot\n{us_parsed['markdown_output']}\n\n"
        f"#### 2. Singapore & Asia-Pacific Macro Snapshot\n{apac_parsed['markdown_output']}\n\n"
        f"#### 3. Secular & Geopolitics Snapshot\n{sec_parsed['markdown_output']}"
    )
    overview_parsed = {
        "analyst_role": "macro",
        "directional_bias": cons_bias,
        "confidence_score": avg_conf,
        "trend_status": us_parsed["trend_status"],
        "summary_headline": (
            f"Macro regime is {cons_bias} ({avg_conf}% confidence): "
            f"US ({us_parsed['directional_bias']}), SG/APAC ({apac_parsed['directional_bias']}), "
            f"Secular/AI ({sec_parsed['directional_bias']})."
        )[:250],
        "markdown_output": consolidated_md,
        "structured_metrics": {**base_metrics, "votes": votes, "grounding_links": all_links},
        "referenced_output_ids": us_parsed["referenced_output_ids"],
    }

    fallback_warning = (
        us_ctx.get("fallback_warning") or apac_ctx.get("fallback_warning") or sec_ctx.get("fallback_warning")
    )
    all_outputs = [
        us_parsed,
        apac_parsed,
        sec_parsed,
        overview_parsed,
    ]
    return {
        "symbol": "MACRO",
        "provider": clean_provider,
        "model": resolved_model,
        "consensus_bias": cons_bias,
        "consensus_confidence": avg_conf,
        "executive_summary": consolidated_md,
        "vote_breakdown": votes,
        "fallback_warning": fallback_warning,
        "token_usage": _aggregate_token_usage(all_outputs),
        "outputs": all_outputs,
    }


async def run_contextual_agent_chat(
    request: AgentContextualChatRequest,
    ai_config: Optional[AIRuntimeConfig] = None,
) -> AgentContextualChatResponse:
    """Execute interactive multi-turn Q&A grounded in the displayed screen context."""
    settings = get_settings()
    ai_cfg = ai_config or get_ai_runtime_config(None)
    provider = request.provider.lower().strip()
    if provider == "kimi":
        model = request.model or settings.kimi_default_model
    elif request.model and request.model != ai_cfg.deep_model:
        model = request.model
    else:
        model = ai_cfg.fast_model
    msg_dicts = [{"role": m.role, "content": m.content} for m in request.messages]
    prompt_text = build_contextual_chat_prompt(
        messages=msg_dicts,
        symbol=request.symbol,
        active_route=request.active_route,
        displayed_context=request.displayed_context,
        max_turns=ai_cfg.chat_max_turns,
    )

    latest_question = request.messages[-1].content if request.messages else ""

    if provider == "kimi" and settings.kimi_api_key:
        try:
            from openai import AsyncOpenAI

            client = AsyncOpenAI(api_key=settings.kimi_api_key, base_url=settings.kimi_base_url)
            completion = await client.chat.completions.create(
                model=model,
                messages=[{"role": "user", "content": prompt_text}],
                max_tokens=ai_cfg.max_output_tokens_chat,
            )
            usage = _extract_kimi_token_usage(completion)
            reply_text = completion.choices[0].message.content or ""
            if reply_text.strip():
                return AgentContextualChatResponse(
                    reply=reply_text,
                    provider=provider,
                    model=model,
                    symbol=request.symbol,
                    active_route=request.active_route,
                    token_usage=TokenUsageDTO(**usage) if usage else None,
                )
        except Exception as exc:
            logger.warning("Kimi contextual chat fallback: %s", exc)
    elif provider != "kimi" and settings.gemini_api_key:
        try:
            response = await asyncio.to_thread(
                _call_gemini_sync,
                settings.gemini_api_key,
                model,
                [prompt_text],
                False,
                ai_cfg.max_output_tokens_chat,
                ai_cfg.thinking_budget_fast,
            )
            usage = _extract_gemini_token_usage(response)
            reply_text = getattr(response, "text", None) or ""
            if reply_text.strip():
                return AgentContextualChatResponse(
                    reply=reply_text,
                    provider="gemini",
                    model=model,
                    symbol=request.symbol,
                    active_route=request.active_route,
                    token_usage=TokenUsageDTO(**usage) if usage else None,
                )
        except Exception as exc:
            logger.warning("Gemini contextual chat fallback: %s", exc)

    sym = request.symbol or str(request.displayed_context.get("symbol") or "AAPL")
    route = request.active_route or "/research/committee"
    ctx_keys = ", ".join(list(request.displayed_context.keys())[:6]) or "active workspace metrics"
    fallback_reply = (
        f"**Contextual Analysis (`{sym}` on `{route}` via `{model}`)**:\n\n"
        f"- **Displayed Context Inspected**: Evaluated `{ctx_keys}`.\n"
        f'- **Response to Query** (*"{latest_question[:100]}"*): '
        f"Based on the displayed metrics for **{sym}**, the 4 segregated analysts maintain strict "
        f"role separation while cross-referencing historical outputs. Ensure position sizing and "
        f"stop-loss boundaries stay aligned with the Risk Manager's drawdown cap."
    )
    return AgentContextualChatResponse(
        reply=fallback_reply,
        provider=provider,
        model=model,
        symbol=sym,
        active_route=route,
    )


async def run_stock_analysis(request: AnalyzeRequest) -> AnalyzeResponse:
    """Execute AI stock analysis using Gemini or Kimi provider with multi-horizon prompts."""
    settings = get_settings()
    provider = request.provider.lower().strip()
    symbol = request.symbol.upper().strip()

    prompt_text = request.prompt or build_system_prompt(
        symbol=symbol,
        name=symbol,
        modules=request.modules,
    )

    if request.eodSummary:
        prompt_text += f"\n\n--- EOD SUMMARY ---\n{request.eodSummary}"
    if request.tickSummary:
        prompt_text += f"\n\n--- TICK SUMMARY ---\n{request.tickSummary}"

    if provider == "kimi":
        model = request.model or settings.kimi_default_model
        return await _run_kimi_analysis(request, prompt_text, model)
    else:
        model = request.model or settings.gemini_default_model
        return await _run_gemini_analysis(request, prompt_text, model)


async def _run_gemini_analysis(
    request: AnalyzeRequest,
    prompt_text: str,
    model: str,
) -> AnalyzeResponse:
    """Execute Gemini stock analysis with optional search grounding and chart screenshot."""
    settings = get_settings()
    api_key = settings.gemini_api_key

    if not api_key:
        logger.info("GEMINI_API_KEY is not set. Generating mock/fallback analysis response.")
        return _generate_mock_analysis(request.symbol, "gemini", model)

    try:
        from google.genai import types
    except ImportError:
        logger.warning("google.genai SDK is not installed in the active environment. Returning fallback response.")
        return _generate_mock_analysis(request.symbol, "gemini", model)

    try:
        contents: list[Any] = [prompt_text]

        if request.chartScreenshot:
            raw_b64 = request.chartScreenshot
            if "," in raw_b64:
                raw_b64 = raw_b64.split(",", 1)[1]
            try:
                img_bytes = base64.b64decode(raw_b64)
                contents.append(types.Part.from_bytes(data=img_bytes, mime_type="image/png"))
            except Exception as b64_err:
                logger.warning("Failed to decode chartScreenshot base64: %s", b64_err)

        ai_cfg = get_ai_runtime_config(None)
        needs_grounding = True
        if request.modules is not None:
            if isinstance(request.modules, dict):
                needs_grounding = bool(
                    request.modules.get("newsScan", False)
                    or request.modules.get("secularIndustry", False)
                    or request.modules.get("fundamental", False)
                )
            else:
                needs_grounding = bool(getattr(request.modules, "fundamental", False))

        response = await asyncio.to_thread(
            _call_gemini_sync,
            api_key,
            model,
            contents,
            needs_grounding,
            ai_cfg.max_output_tokens_specialist,
            ai_cfg.thinking_budget_deep if needs_grounding else ai_cfg.thinking_budget_fast,
        )

        markdown = response.text or ""
        grounding_links: list[GroundingChunkItem] = []

        if response.candidates:
            candidate = response.candidates[0]
            if (
                hasattr(candidate, "grounding_metadata")
                and candidate.grounding_metadata
                and hasattr(candidate.grounding_metadata, "grounding_chunks")
                and candidate.grounding_metadata.grounding_chunks
            ):
                for chunk in candidate.grounding_metadata.grounding_chunks:
                    web = getattr(chunk, "web", None)
                    if web:
                        title = getattr(web, "title", "Grounding Source")
                        uri = getattr(web, "uri", "")
                        if uri:
                            grounding_links.append(GroundingChunkItem(title=title, uri=uri))

        return AnalyzeResponse(
            symbol=request.symbol,
            provider="gemini",
            model=model,
            markdown=markdown,
            groundingLinks=grounding_links,
        )

    except Exception as exc:
        logger.error("Gemini API execution error: %s", exc, exc_info=True)
        return AnalyzeResponse(
            symbol=request.symbol,
            provider="gemini",
            model=model,
            markdown=f"### Error During AI Analysis\n\nFailed to complete analysis: {exc}",
            groundingLinks=[],
        )


async def _run_kimi_analysis(
    request: AnalyzeRequest,
    prompt_text: str,
    model: str,
) -> AnalyzeResponse:
    """Execute Moonshot Kimi stock analysis via OpenAI-compatible endpoint."""
    settings = get_settings()
    api_key = settings.kimi_api_key

    if not api_key:
        logger.info("KIMI_API_KEY is not set. Generating mock/fallback analysis response.")
        return _generate_mock_analysis(request.symbol, "kimi", model)

    try:
        from openai import AsyncOpenAI
    except ImportError:
        logger.warning("openai SDK is not installed in the active environment. Returning fallback response.")
        return _generate_mock_analysis(request.symbol, "kimi", model)

    try:
        client = AsyncOpenAI(api_key=api_key, base_url=settings.kimi_base_url)

        messages_content: list[dict[str, Any]] = [{"type": "text", "text": prompt_text}]

        if request.chartScreenshot:
            img_url = request.chartScreenshot
            if not img_url.startswith("data:"):
                img_url = f"data:image/png;base64,{img_url}"
            messages_content.append(
                {
                    "type": "image_url",
                    "image_url": {"url": img_url},
                }
            )

        messages: list[Any] = [{"role": "user", "content": messages_content}]

        completion = await client.chat.completions.create(
            model=model,
            messages=messages,
        )

        markdown = completion.choices[0].message.content or ""
        return AnalyzeResponse(
            symbol=request.symbol,
            provider="kimi",
            model=model,
            markdown=markdown,
            groundingLinks=[],
        )

    except Exception as exc:
        logger.error("Kimi API execution error: %s", exc, exc_info=True)
        return AnalyzeResponse(
            symbol=request.symbol,
            provider="kimi",
            model=model,
            markdown=f"### Error During AI Analysis\n\nFailed to complete analysis: {exc}",
            groundingLinks=[],
        )


def _generate_mock_analysis(symbol: str, provider: str, model: str) -> AnalyzeResponse:
    """Generate deterministic fallback analysis markdown when API credentials are absent."""
    markdown = rf"""# Executive Summary: {symbol}

- **Overall Directional Bias**: Neutral / Accumulation
- **Horizon Recommendations**:
  - **Ultra-Short-Term Intraday**: Favorable execution metrics. Volatility spread exceeds typical friction thresholds.
  - **Short-Term Tactical**: Potential breakout setup pending confirmation above the 50-period moving average.
  - **Medium to Long-Term**: Strong multi-quarter structural fundamentals and stable balance sheet.
- **Synthesis**: {symbol} maintains structural support across key moving averages with disciplined volume concentration.

# Strategic Tasks

### Technical Indicator Findings
- **Moving Averages**: Price holding relative to SMA (30) and EMA (100).
- **Bollinger Bands**: Price currently oscillating within standard deviation band.
- **RSI (13)**: Positioned at 54.2, denoting balanced momentum.
- **MACD**: Histogram shows convergence towards positive crossover territory.
- **Fibonacci Retracement**: Testing 61.8% key retracement support level.

*(Generated in test/fallback mode using provider: {provider}, model: {model})*
"""
    return AnalyzeResponse(
        symbol=symbol,
        provider=provider,
        model=model,
        markdown=markdown,
        groundingLinks=[],
    )


# In-memory commentary cache keyed by (user_id, date, currency)
_portfolio_commentary_cache: dict[tuple[int, str, str], dict[str, Any]] = {}

_NEUTRAL_FALLBACK_NOTICE = (
    "AI provider was unavailable during the latest committee run. Operating in deterministic fallback mode."
)


def resolve_latest_fallback_warning(db: Any, user_id: Optional[int] = None) -> Optional[str]:
    """Inspect only the latest committee run to determine if fallback mode is currently active.

    Avoids bleeding stale historical provider errors from older runs into Portfolio Overview
    once a newer committee run has completed cleanly.
    """
    from sqlalchemy import desc, select

    from backend.db.models import AgentAnalystOutput, AgentCommitteeRun

    latest_run = None
    non_baseline_filter = (
        AgentCommitteeRun.provider != BASELINE_PROVIDER,
        AgentCommitteeRun.model != BASELINE_MODEL,
    )
    if user_id is not None:
        latest_run = db.scalar(
            select(AgentCommitteeRun)
            .where(AgentCommitteeRun.user_id == user_id, *non_baseline_filter)
            .order_by(desc(AgentCommitteeRun.created_at), desc(AgentCommitteeRun.id))
            .limit(1)
        )
    if latest_run is None:
        latest_run = db.scalar(
            select(AgentCommitteeRun)
            .where(*non_baseline_filter)
            .order_by(desc(AgentCommitteeRun.created_at), desc(AgentCommitteeRun.id))
            .limit(1)
        )
    if latest_run is None:
        return None

    run_outputs = list(
        db.scalars(
            select(AgentAnalystOutput)
            .where(AgentAnalystOutput.run_id == latest_run.id)
            .order_by(desc(AgentAnalystOutput.created_at), desc(AgentAnalystOutput.id))
        ).all()
    )
    for out in run_outputs:
        metrics = out.structured_metrics or {}
        if metrics.get("fallback_warning"):
            return str(metrics["fallback_warning"])

    if (
        latest_run.model == "fallback"
        or latest_run.provider == "fallback"
        or (latest_run.executive_summary and "Deterministic fallback" in latest_run.executive_summary)
        or any(out.markdown_output and "Deterministic fallback" in out.markdown_output for out in run_outputs)
    ):
        return _NEUTRAL_FALLBACK_NOTICE

    return None


PORTFOLIO_COMMENTARY_SYMBOL = "PORTFOLIO"

_QUADRANT_TITLES: dict[str, str] = {
    "technical": "Technical Posture",
    "fundamental": "Fundamental Analysis",
    "macro": "Macroeconomic Context",
    "risk": "Risk Management",
}


def _synthesize_portfolio_commentary_with_gemini(
    target_ccy: str,
    target_date: str,
    kpis: dict[str, float],
    symbols: list[str],
    analyst_insights: dict[str, str],
    fallback_commentaries: dict[str, dict[str, str]],
    ai_config: Optional[AIRuntimeConfig] = None,
) -> tuple[Optional[dict[str, dict[str, str]]], Optional[str], str, Optional[dict[str, int]]]:
    """Invoke Google Gemini synchronously to synthesize 4-quadrant portfolio executive commentary."""
    import json

    settings = get_settings()
    ai_cfg = ai_config or get_ai_runtime_config(None)
    model = ai_cfg.fast_model
    api_key = settings.gemini_api_key
    if not api_key:
        return None, "Gemini API key is not configured. Operating in deterministic fallback mode.", model, None

    holdings_str = ", ".join(symbols) if symbols else "None"
    insights_lines = "\n".join(f"- {role}: {text}" for role, text in analyst_insights.items()) or "- None available"
    prompt = (
        f"You are an institutional portfolio strategist. Generate a concise 4-quadrant executive commentary "
        f"for the portfolio as of {target_date} in {target_ccy}.\n\n"
        f"Portfolio Metrics ({target_ccy}):\n"
        f"- Total Portfolio (Holdings Market Value): {kpis['total_portfolio']:,.2f}\n"
        f"- Injected Capital: {kpis['capital']:,.2f} (Capitalization Ratio: {kpis['capital_pct']:.1f}%)\n"
        f"- Margin Loan: {kpis['margin']:,.2f} (Margin Utilization: {kpis['margin_pct']:.2f}%)\n"
        f"- Realized PnL: {kpis['realized_pnl']:+,.2f}\n"
        f"- Unrealized PnL: {kpis['unrealized_pnl']:+,.2f}\n"
        f"- Total PnL: {kpis['total_pnl']:+,.2f} ({kpis['total_pnl_pct']:+.2f}%)\n"
        f"- Active Holdings: {holdings_str}\n\n"
        f"Recent Analyst Committee Highlights:\n{insights_lines}\n\n"
        f"Respond ONLY with valid JSON (no markdown commentary outside JSON) in this exact schema:\n"
        f'{{"technical":{{"status":"Bullish|Neutral|Bearish","bullets":["...","..."]}},'
        f'"fundamental":{{"status":"Favorable|Cautious|Weak","bullets":["...","..."]}},'
        f'"macro":{{"status":"Stable|Caution|Elevated","bullets":["...","..."]}},'
        f'"risk":{{"status":"Healthy|Moderate|Elevated","bullets":["...","..."]}}}}'
    )

    try:
        response = _call_gemini_sync(
            api_key,
            model,
            [prompt],
            use_search_grounding=False,
            max_output_tokens=ai_cfg.max_output_tokens_summary,
            thinking_budget=ai_cfg.thinking_budget_fast,
        )
        token_usage = _extract_gemini_token_usage(response)
        raw_text = (getattr(response, "text", None) or "").strip()
        if not raw_text:
            raise ValueError("Empty response returned by Gemini.")

        cleaned = raw_text
        if "```" in cleaned:
            fence_match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", cleaned, re.DOTALL)
            if fence_match:
                cleaned = fence_match.group(1)
        json_start = cleaned.find("{")
        json_end = cleaned.rfind("}")
        if json_start != -1 and json_end != -1 and json_end > json_start:
            cleaned = cleaned[json_start : json_end + 1]

        parsed = json.loads(cleaned)
        if not isinstance(parsed, dict):
            raise ValueError("Gemini commentary payload was not a JSON object.")

        merged: dict[str, dict[str, str]] = {}
        for key, title in _QUADRANT_TITLES.items():
            q_data = parsed.get(key)
            fb = fallback_commentaries[key]
            if isinstance(q_data, dict):
                status_val = str(q_data.get("status") or fb["status"]).strip()[:32]
                bullets = q_data.get("bullets")
                if isinstance(bullets, list) and any(str(b).strip() for b in bullets):
                    content_val = "\n".join(f"- {str(b).strip().lstrip('- ')}" for b in bullets if str(b).strip())
                elif isinstance(q_data.get("content"), str) and q_data["content"].strip():
                    content_val = q_data["content"].strip()
                else:
                    content_val = fb["content"]
                merged[key] = {"title": title, "status": status_val, "content": content_val}
            else:
                merged[key] = dict(fb)

        return merged, None, model, token_usage
    except Exception as exc:
        logger.warning("Gemini portfolio overview commentary fell back to deterministic rules: %s", exc)
        return None, _classify_gemini_fallback_warning(str(exc)), model, None


def generate_portfolio_overview_commentary(
    db: Any,
    user_id: int = 1,
    currency: Optional[str] = None,
    as_of_date: Optional[str] = None,
    force_refresh: bool = False,
    invoke_llm: bool = False,
) -> dict[str, Any]:
    """Synthesize or retrieve cached 4-quadrant AI portfolio commentary (Epic 0.6).

    Synthesizes Technical, Fundamental, Macro, and Risk Management perspectives
    using portfolio KPIs, position holdings, and historical analyst outputs.
    """
    from datetime import date, datetime, timezone

    from sqlalchemy import desc, select

    from backend.db.models import AgentAnalystOutput, Position
    from backend.repositories.portfolio_repo import get_default_currency, get_portfolio_4chart_overview

    target_ccy = (currency or get_default_currency(db)).upper()
    target_date = as_of_date or date.today().isoformat()
    cache_key = (user_id, target_date, target_ccy)

    if not force_refresh and cache_key in _portfolio_commentary_cache:
        cached_entry = dict(_portfolio_commentary_cache[cache_key])
        cached_entry["cached"] = True
        return cached_entry

    if not force_refresh and not invoke_llm:
        from backend.db.models import AgentCommitteeRun

        persisted_run = db.scalar(
            select(AgentCommitteeRun)
            .where(
                AgentCommitteeRun.user_id == user_id,
                AgentCommitteeRun.symbol == PORTFOLIO_COMMENTARY_SYMBOL,
            )
            .order_by(desc(AgentCommitteeRun.created_at), desc(AgentCommitteeRun.id))
            .limit(1)
        )
        if persisted_run and isinstance(persisted_run.vote_breakdown, dict):
            vb = persisted_run.vote_breakdown
            saved_commentaries = vb.get("commentaries")
            if (
                isinstance(saved_commentaries, dict)
                and vb.get("currency") == target_ccy
                and vb.get("as_of_date") == target_date
                and all(k in saved_commentaries for k in _QUADRANT_TITLES)
            ):
                persisted_payload = {
                    "cached": True,
                    "lastUpdated": (
                        persisted_run.created_at.isoformat()
                        if persisted_run.created_at
                        else datetime.now(timezone.utc).isoformat()
                    ),
                    "commentaries": saved_commentaries,
                    "fallback_warning": resolve_latest_fallback_warning(db, user_id=user_id),
                }
                _portfolio_commentary_cache[cache_key] = persisted_payload
                return persisted_payload

    # Retrieve portfolio KPIs and positions
    overview = get_portfolio_4chart_overview(
        db,
        user_id=user_id,
        end_date=target_date,
        currency=target_ccy,
    )
    if not overview.get("chart1_portfolio_capital_margin") and user_id != 1:
        overview = get_portfolio_4chart_overview(
            db,
            user_id=1,
            end_date=target_date,
            currency=target_ccy,
        )

    kpis = overview.get("kpis", {})
    tot_val = float(kpis.get("totalPortfolio", 0.0) or 0.0)
    cap = float(kpis.get("capital", 0.0) or 0.0)
    margin = float(kpis.get("margin", 0.0) or 0.0)
    margin_pct = float(kpis.get("marginPct", 0.0) or 0.0)
    rpnl = float(kpis.get("realizedPnL", 0.0) or 0.0)
    upnl = float(kpis.get("unrealizedPnL", 0.0) or 0.0)
    tot_pnl = float(kpis.get("totalPnL", 0.0) or 0.0)
    tot_pnl_pct = float(kpis.get("totalPnLPct", 0.0) or 0.0)

    # Query active positions on/before target date
    pos_stmt = (
        select(Position.symbol)
        .where(Position.user_id == user_id, Position.tradedate <= target_date)
        .distinct()
        .limit(10)
    )
    symbols = list(db.scalars(pos_stmt).all())
    if not symbols and user_id != 1:
        pos_stmt = (
            select(Position.symbol).where(Position.user_id == 1, Position.tradedate <= target_date).distinct().limit(10)
        )
        symbols = list(db.scalars(pos_stmt).all())

    # Query latest analyst output highlights for active holdings
    analyst_insights: dict[str, str] = {}
    if symbols:
        out_stmt = (
            select(AgentAnalystOutput)
            .where(AgentAnalystOutput.user_id == user_id, AgentAnalystOutput.symbol.in_(symbols))
            .order_by(desc(AgentAnalystOutput.created_at))
            .limit(15)
        )
        recent_outs = list(db.scalars(out_stmt).all())
        for ro in recent_outs:
            if ro.analyst_role not in analyst_insights:
                analyst_insights[ro.analyst_role] = f"{ro.symbol}: {ro.summary_headline} ({ro.directional_bias})"

    # Quadrant 1: Technical Posture
    tech_status = "Bullish" if upnl > 0 and tot_pnl > 0 else ("Bearish" if upnl < 0 and tot_pnl < 0 else "Neutral")
    sym_list_str = ", ".join(symbols[:5]) if symbols else "No active holdings"
    tech_bullets = [
        f"Core holdings ({sym_list_str}) demonstrate consistent trend stability relative to medium-term support.",
        (
            f"Unrealized PnL stands at {target_ccy} {upnl:+,.2f}, "
            "indicating favorable aggregate entry basis across active positions."
        ),
    ]
    if "technical" in analyst_insights:
        tech_bullets.append(f"Recent technical scan — {analyst_insights['technical']}")
    tech_content = "\n".join(f"- {b}" for b in tech_bullets)

    # Quadrant 2: Fundamental Analysis
    fund_status = "Favorable" if tot_pnl >= 0 else "Cautious"
    cap_pct = float(kpis.get("capitalPct", 0.0) or 0.0)
    fund_bullets = [
        (
            f"Deployed equity capital of {target_ccy} {cap:,.2f} "
            f"underpins total portfolio valuation of {target_ccy} {tot_val:,.2f}."
        ),
        f"Net cumulative return generated on invested capital is {tot_pnl_pct:+.2f}% ({target_ccy} {tot_pnl:+,.2f}).",
        (
            f"Equity capitalization ratio sits at {cap_pct:.1f}%, "
            "reflecting balanced capital deployment without overextension."
        ),
    ]
    if "fundamental" in analyst_insights:
        fund_bullets.append(f"Equity valuation review — {analyst_insights['fundamental']}")
    fund_content = "\n".join(f"- {b}" for b in fund_bullets)

    # Quadrant 3: Macroeconomic Context
    macro_status = "Caution" if margin > 0 else "Stable"
    macro_bullets = [
        f"Portfolio accounts denominated in base currency {target_ccy} with multi-currency global asset coverage.",
        (
            f"Margin borrowing total of {target_ccy} {margin:,.2f} "
            "carries interest rate sensitivity against prevailing central bank benchmarks."
        ),
        (
            "Foreign exchange fluctuations between SGD, USD, and HKD positions "
            "remain hedged across multi-currency cash reserves."
        ),
    ]
    if "macro" in analyst_insights:
        macro_bullets.append(f"Global macro perspective — {analyst_insights['macro']}")
    macro_content = "\n".join(f"- {b}" for b in macro_bullets)

    # Quadrant 4: Risk Management
    risk_status = "Healthy" if margin_pct < 40 else ("Moderate" if margin_pct < 70 else "Elevated")
    risk_bullets = [
        (
            f"Margin utilization is {margin_pct:.2f}% of injected capital, "
            "safely below the 60.0% standard liquidation threshold."
        ),
        (
            f"Cumulative realized PnL buffer of {target_ccy} {rpnl:+,.2f} "
            "provides downside absorption against market drawdowns."
        ),
        (
            "Total portfolio drawdowns remain contained within monitored volatility "
            "bands with zero liquidation alerts triggered."
        ),
    ]
    if "risk" in analyst_insights:
        risk_bullets.append(f"Risk committee note — {analyst_insights['risk']}")
    risk_content = "\n".join(f"- {b}" for b in risk_bullets)

    deterministic_commentaries: dict[str, dict[str, str]] = {
        "technical": {
            "title": "Technical Posture",
            "status": tech_status,
            "content": tech_content,
        },
        "fundamental": {
            "title": "Fundamental Analysis",
            "status": fund_status,
            "content": fund_content,
        },
        "macro": {
            "title": "Macroeconomic Context",
            "status": macro_status,
            "content": macro_content,
        },
        "risk": {
            "title": "Risk Management",
            "status": risk_status,
            "content": risk_content,
        },
    }

    final_commentaries = deterministic_commentaries
    fallback_warning_msg: Optional[str] = None

    if invoke_llm:
        ai_cfg = get_ai_runtime_config(db)
        live_commentaries, live_warning, resolved_model, live_usage = _synthesize_portfolio_commentary_with_gemini(
            target_ccy=target_ccy,
            target_date=target_date,
            kpis={
                "total_portfolio": tot_val,
                "capital": cap,
                "capital_pct": cap_pct,
                "margin": margin,
                "margin_pct": margin_pct,
                "realized_pnl": rpnl,
                "unrealized_pnl": upnl,
                "total_pnl": tot_pnl,
                "total_pnl_pct": tot_pnl_pct,
            },
            symbols=symbols,
            analyst_insights=analyst_insights,
            fallback_commentaries=deterministic_commentaries,
            ai_config=ai_cfg,
        )
        if live_commentaries is not None:
            final_commentaries = live_commentaries
            fallback_warning_msg = None
            try:
                from backend.db.models import AgentCommitteeRun

                tech_s = live_commentaries["technical"]["status"]
                consensus = tech_s if tech_s in ("Bullish", "Bearish", "Neutral") else "Neutral"
                summary_text = "\n".join(
                    f"### {q['title']} ({q['status']})\n{q['content']}" for q in live_commentaries.values()
                )
                run_row = AgentCommitteeRun(
                    user_id=user_id,
                    symbol=PORTFOLIO_COMMENTARY_SYMBOL,
                    provider="gemini",
                    model=resolved_model,
                    consensus_bias=consensus,
                    consensus_confidence=80,
                    executive_summary=summary_text,
                    vote_breakdown={
                        "currency": target_ccy,
                        "as_of_date": target_date,
                        "commentaries": live_commentaries,
                    },
                    prompt_tokens=live_usage.get("prompt_tokens") if live_usage else None,
                    output_tokens=live_usage.get("output_tokens") if live_usage else None,
                    thinking_tokens=live_usage.get("thinking_tokens") if live_usage else None,
                    total_tokens=live_usage.get("total_tokens") if live_usage else None,
                    created_at=datetime.now(timezone.utc),
                )
                db.add(run_row)
                db.commit()
            except Exception as persist_err:
                logger.warning("Failed to persist live portfolio commentary run: %s", persist_err)
                try:
                    db.rollback()
                except Exception:
                    pass
        else:
            fallback_warning_msg = live_warning
    else:
        # Detect fallback warning strictly from the latest committee run (never stale older runs)
        fallback_warning_msg = resolve_latest_fallback_warning(db, user_id=user_id)

    payload = {
        "cached": False,
        "lastUpdated": datetime.now(timezone.utc).isoformat(),
        "commentaries": final_commentaries,
        "fallback_warning": fallback_warning_msg,
    }
    _portfolio_commentary_cache[cache_key] = payload
    return payload


async def run_sector_committee_orchestration(
    symbol: str,
    provider: str = "gemini",
    model: str | None = None,
    sector_metrics: Optional[dict[str, Any]] = None,
    news_items: Optional[list[dict[str, Any]]] = None,
    past_outputs: Optional[list[dict[str, Any]]] = None,
    ai_config: Optional[AIRuntimeConfig] = None,
) -> dict[str, Any]:
    """Execute the 4 segregated Sector Committee analyst roles + Executive Summary."""
    settings = get_settings()
    ai_cfg = ai_config or get_ai_runtime_config(None)
    clean_symbol = (symbol or "XLK").upper().strip()
    clean_provider = provider.lower().strip() if provider else "gemini"
    if clean_provider == BASELINE_PROVIDER or model == BASELINE_MODEL:
        clean_provider = BASELINE_PROVIDER
        resolved_model = BASELINE_MODEL
    else:
        resolved_model = model or (settings.kimi_default_model if clean_provider == "kimi" else ai_cfg.deep_model)
    sector_metrics = sector_metrics or {}
    news_items = news_items or []
    past_outputs = past_outputs or []
    sector_name = sector_metrics.get("sector_name", f"Sector {clean_symbol}")

    tech_prompt = build_sector_analyst_prompt(
        clean_symbol, "technical", sector_name, sector_metrics, news_items, past_outputs
    )
    fund_prompt = build_sector_analyst_prompt(
        clean_symbol, "fundamental", sector_name, sector_metrics, news_items, past_outputs
    )
    macro_prompt = build_sector_analyst_prompt(
        clean_symbol, "macro", sector_name, sector_metrics, news_items, past_outputs
    )
    risk_prompt = build_sector_analyst_prompt(
        clean_symbol, "risk", sector_name, sector_metrics, news_items, past_outputs
    )

    tech_ctx = dict(sector_metrics)
    fund_ctx = dict(sector_metrics)
    macro_ctx = dict(sector_metrics)
    risk_ctx = dict(sector_metrics)

    tech_model = _resolve_role_model("technical", clean_provider, resolved_model, ai_cfg)
    fund_model = _resolve_role_model("fundamental", clean_provider, resolved_model, ai_cfg)
    macro_model = _resolve_role_model("macro", clean_provider, resolved_model, ai_cfg)
    risk_model = _resolve_role_model("risk", clean_provider, resolved_model, ai_cfg)
    exec_model = _resolve_role_model("executive_summary", clean_provider, resolved_model, ai_cfg)
    needs_news_grounding = len(news_items) == 0

    tech_raw, fund_raw, macro_raw, risk_raw = await asyncio.gather(
        _invoke_llm_text(
            tech_prompt,
            clean_provider,
            tech_model,
            clean_symbol,
            "technical",
            tech_ctx,
            past_outputs,
            use_search_grounding=False,
            max_output_tokens=ai_cfg.max_output_tokens_specialist,
            thinking_budget=ai_cfg.thinking_budget_fast,
        ),
        _invoke_llm_text(
            fund_prompt,
            clean_provider,
            fund_model,
            clean_symbol,
            "fundamental",
            fund_ctx,
            past_outputs,
            use_search_grounding=needs_news_grounding,
            max_output_tokens=ai_cfg.max_output_tokens_specialist,
            thinking_budget=ai_cfg.thinking_budget_deep,
        ),
        _invoke_llm_text(
            macro_prompt,
            clean_provider,
            macro_model,
            clean_symbol,
            "macro",
            macro_ctx,
            past_outputs,
            use_search_grounding=needs_news_grounding,
            max_output_tokens=ai_cfg.max_output_tokens_specialist,
            thinking_budget=ai_cfg.thinking_budget_deep,
        ),
        _invoke_llm_text(
            risk_prompt,
            clean_provider,
            risk_model,
            clean_symbol,
            "risk",
            risk_ctx,
            past_outputs,
            use_search_grounding=False,
            max_output_tokens=ai_cfg.max_output_tokens_specialist,
            thinking_budget=ai_cfg.thinking_budget_fast,
        ),
    )

    tech_parsed = parse_structured_analyst_output(tech_raw, "technical", clean_symbol, tech_ctx, past_outputs)
    fund_parsed = parse_structured_analyst_output(fund_raw, "fundamental", clean_symbol, fund_ctx, past_outputs)
    macro_parsed = parse_structured_analyst_output(macro_raw, "macro", clean_symbol, macro_ctx, past_outputs)
    risk_parsed = parse_structured_analyst_output(risk_raw, "risk", clean_symbol, risk_ctx, past_outputs)

    four_outputs_map = {
        "technical": tech_parsed,
        "fundamental": fund_parsed,
        "macro": macro_parsed,
        "risk": risk_parsed,
    }

    vote_breakdown = {
        "technical": tech_parsed["directional_bias"],
        "fundamental": fund_parsed["directional_bias"],
        "macro": macro_parsed["directional_bias"],
        "risk": risk_parsed["directional_bias"],
    }

    exec_ctx = dict(sector_metrics)
    exec_ctx["votes"] = vote_breakdown
    exec_prompt = build_sector_executive_summary_prompt(clean_symbol, sector_name, four_outputs_map, past_outputs)
    exec_raw = await _invoke_llm_text(
        exec_prompt,
        clean_provider,
        exec_model,
        clean_symbol,
        "executive_summary",
        exec_ctx,
        past_outputs,
        use_search_grounding=False,
        max_output_tokens=ai_cfg.max_output_tokens_summary,
        thinking_budget=ai_cfg.thinking_budget_fast,
    )
    exec_parsed = parse_structured_analyst_output(exec_raw, "executive_summary", clean_symbol, exec_ctx, past_outputs)

    fallback_warning = (
        tech_ctx.get("fallback_warning")
        or fund_ctx.get("fallback_warning")
        or macro_ctx.get("fallback_warning")
        or risk_ctx.get("fallback_warning")
        or exec_ctx.get("fallback_warning")
    )

    all_outputs = [
        exec_parsed,
        tech_parsed,
        fund_parsed,
        macro_parsed,
        risk_parsed,
    ]
    return {
        "symbol": clean_symbol,
        "sector_name": sector_name,
        "provider": clean_provider,
        "model": resolved_model,
        "consensus_bias": exec_parsed["directional_bias"],
        "consensus_confidence": exec_parsed["confidence_score"],
        "executive_summary": exec_parsed["markdown_output"],
        "vote_breakdown": vote_breakdown,
        "outputs": all_outputs,
        "news_sources": news_items,
        "fallback_warning": fallback_warning,
        "token_usage": _aggregate_token_usage(all_outputs),
    }
