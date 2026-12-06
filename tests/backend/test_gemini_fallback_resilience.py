"""Tests for Gemini transient disconnect retries, 429 spend-cap classification, and latest-run fallback resolution."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from sqlalchemy.orm import Session

from backend.config import get_settings
from backend.db.models import AgentAnalystOutput, AgentCommitteeRun
from backend.services.agent_orchestrator import (
    BASELINE_MODEL,
    BASELINE_PROVIDER,
    _call_gemini_sync,
    _classify_gemini_fallback_warning,
    _invoke_llm_text,
    _portfolio_commentary_cache,
    generate_portfolio_overview_commentary,
    resolve_latest_fallback_warning,
)


class _DummyModels:
    def __init__(self, effects: list[Any]) -> None:
        self._effects = effects
        self.calls = 0

    def generate_content(self, **_kwargs: Any) -> Any:
        idx = self.calls
        self.calls += 1
        effect = self._effects[idx]
        if isinstance(effect, Exception):
            raise effect
        return effect


def test_call_gemini_sync_retries_transient_disconnect(monkeypatch: pytest.MonkeyPatch) -> None:
    """Retry httpx.RemoteProtocolError ('Server disconnected without sending a response.') and succeed."""
    from google import genai

    settings = get_settings()
    monkeypatch.setattr(settings, "gemini_transient_max_retries", 2)
    monkeypatch.setattr(settings, "gemini_retry_backoff_seconds", 0.0)

    effects: list[Any] = [
        httpx.RemoteProtocolError("Server disconnected without sending a response."),
        SimpleNamespace(text="Live Gemini output after retry."),
    ]
    models = _DummyModels(effects)
    monkeypatch.setattr(genai, "Client", lambda **_kwargs: SimpleNamespace(models=models))

    result = _call_gemini_sync("test-key", "gemini-4-neon", ["hello"], use_search_grounding=False)
    assert result.text == "Live Gemini output after retry."
    assert models.calls == 2


def test_call_gemini_sync_does_not_retry_non_transient_billing_error(monkeypatch: pytest.MonkeyPatch) -> None:
    """Fail fast on 402 RESOURCE_EXHAUSTED without burning retry attempts."""
    from google import genai

    settings = get_settings()
    monkeypatch.setattr(settings, "gemini_transient_max_retries", 2)
    monkeypatch.setattr(settings, "gemini_retry_backoff_seconds", 0.0)

    effects: list[Any] = [
        RuntimeError("402 RESOURCE_EXHAUSTED: prepayment credits depleted"),
        SimpleNamespace(text="Should not be reached"),
    ]
    models = _DummyModels(effects)
    monkeypatch.setattr(genai, "Client", lambda **_kwargs: SimpleNamespace(models=models))

    with pytest.raises(RuntimeError, match="402 RESOURCE_EXHAUSTED"):
        _call_gemini_sync("test-key", "gemini-4-neon", ["hello"], use_search_grounding=False)
    assert models.calls == 1


def test_classify_gemini_fallback_warning_distinguishes_spend_cap_credits_and_rate_limit() -> None:
    """SC-01 & SC-02: Distinguish 429 monthly spending cap, 402 depleted credits, generic 429, and 401."""
    spend_cap_err = (
        "429 RESOURCE_EXHAUSTED. {'error': {'code': 429, 'message': "
        "'Your project has exceeded its monthly spending cap. Please go to AI Studio at https://ai.studio/spend', "
        "'status': 'RESOURCE_EXHAUSTED'}}"
    )
    msg_cap = _classify_gemini_fallback_warning(spend_cap_err)
    assert "429" in msg_cap
    assert "monthly spending cap" in msg_cap.lower()
    assert "402" not in msg_cap
    assert "credits depleted" not in msg_cap.lower()

    temp_cap_err = (
        "429 RESOURCE_EXHAUSTED. Your project is temporarily rate-limited "
        "to prevent exceeding its monthly spending cap."
    )
    msg_temp_cap = _classify_gemini_fallback_warning(temp_cap_err)
    assert "429" in msg_temp_cap
    assert "spending cap" in msg_temp_cap.lower()
    assert "402" not in msg_temp_cap

    credits_err = "402 RESOURCE_EXHAUSTED. Your prepayment credits are depleted."
    msg_credits = _classify_gemini_fallback_warning(credits_err)
    assert "402" in msg_credits
    assert "credits depleted" in msg_credits.lower()

    generic_429 = "429 RESOURCE_EXHAUSTED. Quota exceeded for quota metric."
    msg_429 = _classify_gemini_fallback_warning(generic_429)
    assert "429" in msg_429
    assert "402" not in msg_429

    auth_err = "401 API_KEY_INVALID"
    msg_auth = _classify_gemini_fallback_warning(auth_err)
    assert "invalid or unauthorized" in msg_auth.lower()


@pytest.mark.asyncio
async def test_invoke_llm_text_avoids_double_period_on_provider_error(monkeypatch: pytest.MonkeyPatch) -> None:
    """Format fallback_warning without a trailing double period when exception ends with a period."""
    settings = get_settings()
    monkeypatch.setattr(settings, "gemini_api_key", "test-key")

    def _always_disconnect(*_args: Any, **_kwargs: Any) -> Any:
        raise httpx.RemoteProtocolError("Server disconnected without sending a response.")

    monkeypatch.setattr("backend.services.agent_orchestrator._call_gemini_sync", _always_disconnect)

    metrics: dict[str, Any] = {}
    await _invoke_llm_text(
        prompt_text="Analyze 5E2.SI",
        provider="gemini",
        model="gemini-4-neon",
        symbol="5E2.SI",
        role_tag="fundamental",
        domain_metrics=metrics,
        past_outputs=[],
    )
    warning = metrics.get("fallback_warning", "")
    assert "Server disconnected without sending a response. Operating in deterministic fallback mode." in warning
    assert ".." not in warning


def test_resolve_latest_fallback_warning_ignores_stale_historical_errors(
    db_session: Session,
    seed_test_data: dict[str, Any],
) -> None:
    """A clean latest committee run clears stale fallback_warning rows from older runs."""
    now = datetime.now(timezone.utc)
    older_time = now - timedelta(days=4)

    stale_run = AgentCommitteeRun(
        user_id=1,
        symbol="0700.HK",
        provider="gemini",
        model="gemini-4-neon",
        consensus_bias="Neutral",
        consensus_confidence=60,
        executive_summary="Older run with a single transient disconnect.",
        created_at=older_time,
    )
    db_session.add(stale_run)
    db_session.flush()
    db_session.add(
        AgentAnalystOutput(
            run_id=stale_run.id,
            user_id=1,
            symbol="0700.HK",
            analyst_role="fundamental",
            directional_bias="Neutral",
            confidence_score=60,
            trend_status="Initiation",
            summary_headline="Stale fallback output",
            markdown_output="Deterministic fallback report.",
            structured_metrics={
                "fallback_warning": (
                    "Google Gemini provider error: Server disconnected without sending a response. "
                    "Operating in deterministic fallback mode."
                )
            },
            created_at=older_time,
        )
    )

    latest_run = AgentCommitteeRun(
        user_id=1,
        symbol="5E2.SI",
        provider="gemini",
        model="gemini-4-neon",
        consensus_bias="Bullish",
        consensus_confidence=78,
        executive_summary="Clean Gemini synthesis completed successfully.",
        created_at=now,
    )
    db_session.add(latest_run)
    db_session.flush()
    db_session.add(
        AgentAnalystOutput(
            run_id=latest_run.id,
            user_id=1,
            symbol="5E2.SI",
            analyst_role="technical",
            directional_bias="Bullish",
            confidence_score=78,
            trend_status="Continuation",
            summary_headline="Clean technical output",
            markdown_output="Live Gemini technical commentary.",
            structured_metrics={"rsi": 55.2},
            created_at=now,
        )
    )
    db_session.commit()

    assert resolve_latest_fallback_warning(db_session, user_id=1) is None

    _portfolio_commentary_cache.clear()
    commentary = generate_portfolio_overview_commentary(db_session, user_id=1, force_refresh=True)
    assert commentary["fallback_warning"] is None


def test_resolve_latest_fallback_warning_ignores_intentional_quantitative_baseline(
    db_session: Session,
    seed_test_data: dict[str, Any],
) -> None:
    """SC-07: Intentional 08:00 SGT quantitative baseline runs never trigger amber error warnings."""
    now = datetime.now(timezone.utc)
    baseline_run = AgentCommitteeRun(
        user_id=1,
        symbol="XLK",
        provider=BASELINE_PROVIDER,
        model=BASELINE_MODEL,
        consensus_bias="Bullish",
        consensus_confidence=80,
        executive_summary="Deterministic fallback quantitative baseline summary.",
        created_at=now,
    )
    db_session.add(baseline_run)
    db_session.flush()
    db_session.add(
        AgentAnalystOutput(
            run_id=baseline_run.id,
            user_id=1,
            symbol="XLK",
            analyst_role="technical",
            directional_bias="Bullish",
            confidence_score=80,
            trend_status="Continuation",
            summary_headline="Baseline technical",
            markdown_output="Deterministic fallback output.",
            structured_metrics={},
            created_at=now,
        )
    )
    db_session.commit()

    assert resolve_latest_fallback_warning(db_session, user_id=1) is None


def test_resolve_latest_fallback_warning_surfaces_active_error_without_hardcoded_402(
    db_session: Session,
    seed_test_data: dict[str, Any],
) -> None:
    """When the latest run itself fell back, return its exact warning or neutral notice (never fake 402)."""
    now = datetime.now(timezone.utc)
    run_with_msg = AgentCommitteeRun(
        user_id=1,
        symbol="5E2.SI",
        provider="gemini",
        model="gemini-4-neon",
        consensus_bias="Neutral",
        consensus_confidence=55,
        executive_summary="Summary text.",
        created_at=now,
    )
    db_session.add(run_with_msg)
    db_session.flush()
    db_session.add(
        AgentAnalystOutput(
            run_id=run_with_msg.id,
            user_id=1,
            symbol="5E2.SI",
            analyst_role="risk",
            directional_bias="Neutral",
            confidence_score=55,
            trend_status="Initiation",
            summary_headline="Fallback risk note",
            markdown_output="Deterministic fallback output.",
            structured_metrics={
                "fallback_warning": (
                    "Google Gemini provider error: Server disconnected without sending a response. "
                    "Operating in deterministic fallback mode."
                )
            },
            created_at=now,
        )
    )
    db_session.commit()

    warning = resolve_latest_fallback_warning(db_session, user_id=1)
    assert warning is not None
    assert "Server disconnected without sending a response" in warning
    assert "402" not in warning

    later = now + timedelta(seconds=10)
    run_neutral = AgentCommitteeRun(
        user_id=1,
        symbol="5E2.SI",
        provider="gemini",
        model="fallback",
        consensus_bias="Neutral",
        consensus_confidence=50,
        executive_summary="Deterministic fallback synthesis.",
        created_at=later,
    )
    db_session.add(run_neutral)
    db_session.commit()

    neutral_warning = resolve_latest_fallback_warning(db_session, user_id=1)
    assert neutral_warning is not None
    assert "deterministic fallback mode" in neutral_warning.lower()
    assert "402" not in neutral_warning
