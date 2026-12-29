"""Tests for Epic 1.2: AI Analysis Cost Optimization (Option B)."""

from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from backend.db.models import AgentAnalystOutput, AgentCommitteeRun, SysValue
from backend.repositories import committee_repo, sys_repo
from backend.schemas.committee import AgentChatMessage, AgentContextualChatRequest
from backend.services import agent_orchestrator, prompt_builder


def _make_fake_gemini_response(
    text: str,
    prompt_tokens: int = 400,
    output_tokens: int = 180,
    thinking_tokens: int = 40,
    finish_reason: str = "STOP",
) -> Any:
    return SimpleNamespace(
        text=text,
        candidates=[SimpleNamespace(finish_reason=finish_reason, grounding_metadata=None)],
        usage_metadata=SimpleNamespace(
            prompt_token_count=prompt_tokens,
            candidates_token_count=output_tokens,
            thoughts_token_count=thinking_tokens,
            total_token_count=prompt_tokens + output_tokens + thinking_tokens,
        ),
    )


def test_ai_runtime_config_reads_sysvalue_overrides_and_fallbacks(db_session: Session) -> None:
    """Verify get_ai_runtime_config resolves defaults and applies public.sysvalue overrides."""
    default_cfg = sys_repo.get_ai_runtime_config(db_session)
    assert default_cfg.fast_model == "gemini-4-hydrogen"
    assert default_cfg.deep_model == "gemini-4-neon"
    assert default_cfg.max_output_tokens_specialist == 1500
    assert default_cfg.max_output_tokens_summary == 900
    assert default_cfg.max_output_tokens_chat == 1000
    assert default_cfg.thinking_budget_fast == 256
    assert default_cfg.thinking_budget_deep == 1024
    assert default_cfg.macro_cache_ttl_hours == 24
    assert default_cfg.chat_max_turns == 8
    assert default_cfg.daily_reuse_enabled is True

    db_session.add_all(
        [
            SysValue(name="AI_FAST_MODEL", type="STRING", strvalue="gemini-4-argon"),
            SysValue(name="AI_MAX_OUTPUT_TOKENS_SPECIALIST", type="NUMBER", numvalue=1200.0),
            SysValue(name="AI_CHAT_MAX_TURNS", type="NUMBER", numvalue=6.0),
            SysValue(name="AI_DAILY_REUSE_ENABLED", type="STRING", strvalue="false"),
        ]
    )
    db_session.commit()

    overridden = sys_repo.get_ai_runtime_config(db_session)
    assert overridden.fast_model == "gemini-4-argon"
    assert overridden.max_output_tokens_specialist == 1200
    assert overridden.chat_max_turns == 6
    assert overridden.daily_reuse_enabled is False


def test_prompt_compaction_and_chat_turn_window() -> None:
    """Verify compact JSON serialization, cached-macro prompt mode, and chat turn slicing."""
    tech_prompt = prompt_builder.build_technical_analyst_prompt("AAPL", {"latest_close": 190.5, "rsi_13": 55.2}, [])
    assert '{"latest_close":190.5,"rsi_13":55.2}' in tech_prompt
    assert "Output Length Discipline" in tech_prompt

    macro_prompt = prompt_builder.build_macro_strategist_prompt(
        "AAPL",
        {"yield_spread_10y_2y": "+0.15%"},
        [],
        use_cached_macro_only=True,
    )
    assert "without repeating web searches" in macro_prompt

    messages = [{"role": "user" if i % 2 == 0 else "assistant", "content": f"Turn #{i}"} for i in range(12)]
    chat_prompt = prompt_builder.build_contextual_chat_prompt(
        messages=messages,
        symbol="AAPL",
        active_route="/research/committee",
        displayed_context={"symbol": "AAPL", "activeRunId": 10},
        max_turns=4,
    )
    assert "Turn #0" not in chat_prompt
    assert "Turn #7" not in chat_prompt
    assert "Turn #8" in chat_prompt
    assert "Turn #11" in chat_prompt
    assert '{"symbol":"AAPL","activeRunId":10}' in chat_prompt


def test_technical_context_omits_recent_candles(db_session: Session, seed_test_data: dict[str, Any]) -> None:
    """Verify technical_context drops raw recent_candles array."""
    contexts = committee_repo.build_domain_contexts_for_symbol(db=db_session, symbol="AAPL", user_id=1)
    assert "recent_candles" not in contexts["technical_context"]


@pytest.mark.asyncio
async def test_committee_model_tiering_grounding_and_headline_summary() -> None:
    """Verify 2-tier routing, selective macro grounding, role-filtered history, headline-only summary, and tokens."""
    recorded_calls: list[dict[str, Any]] = []

    def fake_call_gemini(
        api_key: str,
        model: str,
        contents: list[Any],
        use_search_grounding: bool = False,
        max_output_tokens: int | None = None,
        thinking_budget: int | None = None,
    ) -> Any:
        prompt_str = str(contents[0])
        recorded_calls.append(
            {
                "model": model,
                "prompt": prompt_str,
                "use_search_grounding": use_search_grounding,
                "max_output_tokens": max_output_tokens,
                "thinking_budget": thinking_budget,
            }
        )
        return _make_fake_gemini_response(
            "DIRECTIONAL_BIAS: Bullish\n"
            "CONFIDENCE_SCORE: 82\n"
            "TREND_STATUS: Continuation\n"
            "SUMMARY_HEADLINE: Concise test headline.\n\n"
            "### Section 1\nUNIQUE_FULL_BODY_MARKER_SHOULD_NOT_REACH_EXEC_SUMMARY",
            prompt_tokens=300,
            output_tokens=150,
            thinking_tokens=50,
        )

    past_outputs = [
        {"id": 1, "analyst_role": "technical", "summary_headline": "PRIOR_TECH_ONLY", "directional_bias": "Bullish"},
        {"id": 2, "analyst_role": "fundamental", "summary_headline": "PRIOR_FUND_ONLY", "directional_bias": "Bullish"},
        {"id": 3, "analyst_role": "macro", "summary_headline": "PRIOR_MACRO_ONLY", "directional_bias": "Neutral"},
        {"id": 4, "analyst_role": "risk", "summary_headline": "PRIOR_RISK_ONLY", "directional_bias": "Bullish"},
    ]

    with (
        patch.object(agent_orchestrator, "_call_gemini_sync", side_effect=fake_call_gemini),
        patch.object(
            agent_orchestrator,
            "get_settings",
            return_value=SimpleNamespace(
                gemini_api_key="fake-key",
                kimi_api_key="",
                kimi_default_model="kimi-k2-0711-preview",
                gemini_default_model="gemini-4-neon",
                gemini_fast_model="gemini-4-hydrogen",
            ),
        ),
    ):
        result = await agent_orchestrator.run_committee_orchestration(
            symbol="AAPL",
            provider="gemini",
            model="gemini-4-neon",
            technical_context={"latest_close": 190.0},
            fundamental_context={"company_name": "Apple"},
            macro_context={"yield_spread_10y_2y": "+0.10%"},
            risk_context={"current_price": 190.0},
            past_outputs=past_outputs,
            ai_config=sys_repo.get_ai_runtime_config(None),
            use_fresh_macro_cache=True,
            lookback_runs=3,
        )

    assert len(recorded_calls) == 5
    # Calls 0..3 are technical, fundamental, macro, risk; call 4 is executive_summary
    tech_call, fund_call, macro_call, risk_call, exec_call = recorded_calls

    assert tech_call["model"] == "gemini-4-hydrogen"
    assert tech_call["use_search_grounding"] is False
    assert tech_call["thinking_budget"] == 256
    assert "PRIOR_TECH_ONLY" in tech_call["prompt"]
    assert "PRIOR_FUND_ONLY" not in tech_call["prompt"]

    assert fund_call["model"] == "gemini-4-neon"
    assert fund_call["use_search_grounding"] is True
    assert fund_call["thinking_budget"] == 1024

    assert macro_call["model"] == "gemini-4-neon"
    assert macro_call["use_search_grounding"] is False  # fresh macro cache skips search grounding

    assert risk_call["model"] == "gemini-4-hydrogen"
    assert risk_call["use_search_grounding"] is False

    assert exec_call["model"] == "gemini-4-hydrogen"
    assert exec_call["max_output_tokens"] == 900
    assert "UNIQUE_FULL_BODY_MARKER_SHOULD_NOT_REACH_EXEC_SUMMARY" not in exec_call["prompt"]
    assert "Concise test headline." in exec_call["prompt"]

    assert result["token_usage"] == {
        "prompt_tokens": 1500,
        "output_tokens": 750,
        "thinking_tokens": 250,
        "total_tokens": 2500,
    }


@pytest.mark.asyncio
async def test_sector_committee_selective_grounding_and_tiering() -> None:
    """Verify Sector Committee disables grounding on technical/risk and on fundamental/macro when RSS exists."""
    recorded: list[tuple[str, bool]] = []

    def fake_call_gemini(
        api_key: str,
        model: str,
        contents: list[Any],
        use_search_grounding: bool = False,
        max_output_tokens: int | None = None,
        thinking_budget: int | None = None,
    ) -> Any:
        recorded.append((model, use_search_grounding))
        return _make_fake_gemini_response(
            "DIRECTIONAL_BIAS: Bullish\nCONFIDENCE_SCORE: 78\nTREND_STATUS: Continuation\n"
            "SUMMARY_HEADLINE: Sector ok.\n\n### Findings\n- Solid."
        )

    with (
        patch.object(agent_orchestrator, "_call_gemini_sync", side_effect=fake_call_gemini),
        patch.object(
            agent_orchestrator,
            "get_settings",
            return_value=SimpleNamespace(
                gemini_api_key="fake-key",
                kimi_api_key="",
                kimi_default_model="kimi-k2-0711-preview",
                gemini_default_model="gemini-4-neon",
                gemini_fast_model="gemini-4-hydrogen",
            ),
        ),
    ):
        res = await agent_orchestrator.run_sector_committee_orchestration(
            symbol="XLK",
            provider="gemini",
            model="gemini-4-neon",
            sector_metrics={"sector_name": "Information Technology", "returns": {"1M": 2.0}},
            news_items=[{"title": "Tech rallies", "url": "https://example.com", "publisher": "Yahoo"}],
            past_outputs=[],
            ai_config=sys_repo.get_ai_runtime_config(None),
        )

    assert len(recorded) == 5
    # With RSS news present, none of the 5 calls should enable search grounding
    assert all(grounding is False for _, grounding in recorded)
    assert recorded[0][0] == "gemini-4-hydrogen"  # technical
    assert recorded[1][0] == "gemini-4-neon"  # fundamental
    assert recorded[2][0] == "gemini-4-neon"  # macro
    assert recorded[3][0] == "gemini-4-hydrogen"  # risk
    assert recorded[4][0] == "gemini-4-hydrogen"  # executive_summary
    assert res["token_usage"]["total_tokens"] > 0


@pytest.mark.asyncio
async def test_contextual_chat_uses_fast_tier_and_returns_token_usage() -> None:
    """Verify contextual chat routes to Fast tier and returns token_usage."""
    captured: dict[str, Any] = {}

    def fake_call_gemini(
        api_key: str,
        model: str,
        contents: list[Any],
        use_search_grounding: bool = False,
        max_output_tokens: int | None = None,
        thinking_budget: int | None = None,
    ) -> Any:
        captured["model"] = model
        captured["max_output_tokens"] = max_output_tokens
        captured["thinking_budget"] = thinking_budget
        return _make_fake_gemini_response(
            "Concise chat answer.", prompt_tokens=210, output_tokens=60, thinking_tokens=15
        )

    req = AgentContextualChatRequest(
        messages=[AgentChatMessage(role="user", content="Explain risk stop-loss")],
        symbol="AAPL",
        displayed_context={"symbol": "AAPL"},
        provider="gemini",
        model="gemini-4-neon",
    )

    with (
        patch.object(agent_orchestrator, "_call_gemini_sync", side_effect=fake_call_gemini),
        patch.object(
            agent_orchestrator,
            "get_settings",
            return_value=SimpleNamespace(
                gemini_api_key="fake-key",
                kimi_api_key="",
                kimi_default_model="kimi-k2-0711-preview",
                gemini_default_model="gemini-4-neon",
                gemini_fast_model="gemini-4-hydrogen",
            ),
        ),
    ):
        resp = await agent_orchestrator.run_contextual_agent_chat(req, ai_config=sys_repo.get_ai_runtime_config(None))

    assert captured["model"] == "gemini-4-hydrogen"
    assert captured["max_output_tokens"] == 1000
    assert captured["thinking_budget"] == 256
    assert resp.token_usage is not None
    assert resp.token_usage.total_tokens == 285


def test_committee_daily_reuse_guard_and_force_refresh(
    client: TestClient,
    db_session: Session,
    seed_test_data: dict[str, Any],
) -> None:
    """Verify POST /api/v1/committee/run reuses today's live run by default and bypasses on force_refresh."""
    # Seed a clean live run from today with token usage
    today_run = AgentCommitteeRun(
        user_id=1,
        symbol="AAPL",
        provider="gemini",
        model="gemini-4-neon",
        consensus_bias="Bullish",
        consensus_confidence=80,
        executive_summary="Cached today summary.",
        vote_breakdown={"technical": "Bullish", "fundamental": "Bullish", "macro": "Neutral", "risk": "Bullish"},
        prompt_tokens=1100,
        output_tokens=500,
        thinking_tokens=100,
        total_tokens=1700,
        created_at=datetime.now(timezone.utc),
    )
    db_session.add(today_run)
    db_session.flush()
    db_session.add(
        AgentAnalystOutput(
            run_id=today_run.id,
            user_id=1,
            symbol="AAPL",
            analyst_role="executive_summary",
            directional_bias="Bullish",
            confidence_score=80,
            trend_status="Continuation",
            summary_headline="Today cached headline.",
            markdown_output="Cached today summary.",
            structured_metrics={},
            referenced_output_ids=[],
            prompt_tokens=200,
            output_tokens=100,
            thinking_tokens=20,
            total_tokens=320,
            model_used="gemini-4-hydrogen",
        )
    )
    db_session.commit()

    orch_called = {"count": 0}

    async def fake_orch(**kwargs: Any) -> dict[str, Any]:
        orch_called["count"] += 1
        return {
            "symbol": "AAPL",
            "provider": "gemini",
            "model": "gemini-4-neon",
            "consensus_bias": "Bullish",
            "consensus_confidence": 85,
            "executive_summary": "Fresh forced run summary.",
            "vote_breakdown": {"technical": "Bullish", "fundamental": "Bullish", "macro": "Bullish", "risk": "Bullish"},
            "fallback_warning": None,
            "token_usage": {"prompt_tokens": 900, "output_tokens": 400, "thinking_tokens": 80, "total_tokens": 1380},
            "outputs": [
                {
                    "analyst_role": "executive_summary",
                    "directional_bias": "Bullish",
                    "confidence_score": 85,
                    "trend_status": "Continuation",
                    "summary_headline": "Fresh headline.",
                    "markdown_output": "Fresh forced run summary.",
                    "structured_metrics": {},
                    "referenced_output_ids": [],
                    "token_usage": {
                        "prompt_tokens": 900,
                        "output_tokens": 400,
                        "thinking_tokens": 80,
                        "total_tokens": 1380,
                    },
                    "model_used": "gemini-4-hydrogen",
                }
            ],
        }

    with patch("backend.api.v1.committee.run_committee_orchestration", side_effect=fake_orch):
        # 1. Default call (force_refresh=False) should reuse today's run without calling orchestrator
        r1 = client.post("/api/v1/committee/run", json={"symbol": "AAPL"})
        assert r1.status_code == 200
        d1 = r1.json()
        assert d1["id"] == today_run.id
        assert d1["reused_today_run"] is True
        assert d1["token_usage"]["total_tokens"] == 1700
        assert orch_called["count"] == 0

        # 2. Explicit force_refresh=True should execute orchestrator and persist new run with tokens
        r2 = client.post("/api/v1/committee/run", json={"symbol": "AAPL", "force_refresh": True})
        assert r2.status_code == 200
        d2 = r2.json()
        assert d2["id"] != today_run.id
        assert d2["reused_today_run"] is False
        assert d2["token_usage"]["total_tokens"] == 1380
        assert orch_called["count"] == 1


def test_ci_gate_enforces_dev_to_main_branch_promotion_policy() -> None:
    """Verify ci-gate.yml includes Tier 0 branch promotion guard restricting main merges to dev only."""
    from pathlib import Path

    ci_gate = Path(__file__).resolve().parents[2] / ".github" / "workflows" / "ci-gate.yml"
    content = ci_gate.read_text(encoding="utf-8")
    assert "branch-promotion-guard:" in content
    assert "Tier 0: Branch Promotion Policy" in content
    assert '[ "${BASE_REF}" = "main" ] && [ "${HEAD_REF}" != "dev" ]' in content
    assert '[ "${BASE_REF}" = "dev" ] && [ "${HEAD_REF}" = "main" ]' in content
