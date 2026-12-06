"""Backend unit and API tests for Epic 1.1.2 (Option C baseline, per-sector live quota, votes, RSS limit)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from backend.config import get_settings
from backend.db.models import AgentAnalystOutput, AgentCommitteeRun
from backend.repositories.committee_repo import (
    build_sector_committee_context,
    find_today_live_sector_run,
    get_latest_sector_committee_payload,
    normalize_vote_breakdown,
)
from backend.services.agent_orchestrator import (
    BASELINE_MODEL,
    BASELINE_PROVIDER,
    run_sector_committee_orchestration,
)


@pytest.mark.asyncio
async def test_intentional_baseline_orchestration_skips_llm_and_has_no_warning(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """SC-07: Intentional baseline executes deterministically with zero Gemini calls and no fallback_warning."""

    def _fail_if_called(*_args: Any, **_kwargs: Any) -> Any:
        raise AssertionError("Gemini sync client should not be called during intentional baseline mode")

    monkeypatch.setattr("backend.services.agent_orchestrator._call_gemini_sync", _fail_if_called)

    res = await run_sector_committee_orchestration(
        symbol="XLK",
        provider=BASELINE_PROVIDER,
        model=BASELINE_MODEL,
        sector_metrics={
            "symbol": "XLK",
            "sector_name": "Information Technology",
            "weight": 29.5,
            "returns": {"1M": 2.4},
            "rotation": {"quadrant": "Improving", "rs_score": 0.9661, "rs_momentum": 0.04},
        },
        news_items=[],
        past_outputs=[],
    )
    assert res["provider"] == BASELINE_PROVIDER
    assert res["model"] == BASELINE_MODEL
    assert res["fallback_warning"] is None
    assert len(res["outputs"]) == 5


def test_per_sector_live_quota_ignores_baseline_fallback_and_other_sectors(
    db_session: Session,
    seed_test_data: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """SC-07 & SC-08: Quota is per-sector and only counts live, non-baseline, non-fallback runs today."""
    now = datetime.now(timezone.utc)
    monkeypatch.setattr("backend.services.rss_service.fetch_sector_rss_news", lambda *_a, **_k: [])

    # 1. Intentional 08:00 SGT baseline for XLK today -> must NOT consume quota and must NOT warn
    baseline_xlk = AgentCommitteeRun(
        user_id=1,
        symbol="XLK",
        provider=BASELINE_PROVIDER,
        model=BASELINE_MODEL,
        consensus_bias="Bearish",
        consensus_confidence=80,
        executive_summary="### Consolidated Committee Synthesis\n- Baseline quantitative summary.",
        vote_breakdown={"technical": "Bearish", "fundamental": "Bearish", "macro": "Neutral", "risk": "Bearish"},
        created_at=now,
    )
    db_session.add(baseline_xlk)
    db_session.flush()

    payload_baseline = get_latest_sector_committee_payload(db_session, symbol="XLK", user_id=1)
    assert payload_baseline["daily_quota_reached"] is False
    assert payload_baseline["fallback_warning"] is None
    assert payload_baseline["vote_breakdown"]["bullish"] == 0
    assert payload_baseline["vote_breakdown"]["neutral"] == 1
    assert payload_baseline["vote_breakdown"]["bearish"] == 3

    # 2. Failed live run for XLK today -> exposes fallback_warning and must NOT consume quota
    failed_xlk = AgentCommitteeRun(
        user_id=1,
        symbol="XLK",
        provider="gemini",
        model="gemini-4-neon",
        consensus_bias="Neutral",
        consensus_confidence=55,
        executive_summary="Fallback output.",
        vote_breakdown={"technical": "Neutral", "fundamental": "Neutral", "macro": "Neutral", "risk": "Neutral"},
        created_at=now,
    )
    db_session.add(failed_xlk)
    db_session.flush()
    db_session.add(
        AgentAnalystOutput(
            run_id=failed_xlk.id,
            user_id=1,
            symbol="XLK",
            analyst_role="technical",
            directional_bias="Neutral",
            confidence_score=55,
            trend_status="Initiation",
            summary_headline="Fallback tech",
            markdown_output="Deterministic fallback output.",
            structured_metrics={
                "fallback_warning": (
                    "Google Gemini monthly spending cap reached (429 RESOURCE_EXHAUSTED). "
                    "Operating in deterministic fallback mode."
                )
            },
            created_at=now,
        )
    )
    db_session.commit()

    payload_failed = get_latest_sector_committee_payload(db_session, symbol="XLK", user_id=1)
    assert payload_failed["daily_quota_reached"] is False
    assert payload_failed["fallback_warning"] is not None
    assert "429" in payload_failed["fallback_warning"]

    # 3. Clean live run for XLF today -> locks XLF ONLY, does NOT lock XLK
    live_xlf = AgentCommitteeRun(
        user_id=1,
        symbol="XLF",
        provider="gemini",
        model="gemini-4-neon",
        consensus_bias="Bullish",
        consensus_confidence=82,
        executive_summary="Live Gemini 4 Neon synthesis for Financials.",
        vote_breakdown={"technical": "Bullish", "fundamental": "Bullish", "macro": "Bullish", "risk": "Neutral"},
        created_at=now,
    )
    db_session.add(live_xlf)
    db_session.flush()
    db_session.add(
        AgentAnalystOutput(
            run_id=live_xlf.id,
            user_id=1,
            symbol="XLF",
            analyst_role="technical",
            directional_bias="Bullish",
            confidence_score=82,
            trend_status="Continuation",
            summary_headline="Clean live output",
            markdown_output="Live Gemini 4 Neon technical breakdown.",
            structured_metrics={"rs_score": 1.05},
            created_at=now,
        )
    )
    db_session.commit()

    assert find_today_live_sector_run(db_session, "XLF") is not None
    assert find_today_live_sector_run(db_session, "XLK") is None


def test_refresh_sector_committee_endpoint_enforces_per_symbol_quota(
    client: TestClient,
    db_session: Session,
    seed_test_data: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """POST /api/v1/research/sectors/{symbol}/committee/refresh blocks only when that symbol ran live today."""
    client.cookies.set("alpha_sid", seed_test_data["session_sid"])
    monkeypatch.setattr("backend.services.rss_service.fetch_sector_rss_news", lambda *_a, **_k: [])

    now = datetime.now(timezone.utc)
    live_xlf = AgentCommitteeRun(
        user_id=1,
        symbol="XLF",
        provider="gemini",
        model="gemini-4-neon",
        consensus_bias="Bullish",
        consensus_confidence=84,
        executive_summary="Live XLF synthesis.",
        vote_breakdown={"technical": "Bullish", "fundamental": "Bullish", "macro": "Neutral", "risk": "Bullish"},
        created_at=now,
    )
    db_session.add(live_xlf)
    db_session.commit()

    # Refreshing XLF hits its 1/day live quota
    resp_xlf = client.post("/api/v1/research/sectors/XLF/committee/refresh?provider=gemini&model=gemini-4-neon")
    assert resp_xlf.status_code == 200
    body_xlf = resp_xlf.json()
    assert body_xlf["daily_quota_reached"] is True
    assert "XLF" in body_xlf["daily_quota_message"]

    # Refreshing XLK is NOT blocked by XLF's run and dispatches orchestration
    called_models: list[tuple[str, str, str | None]] = []

    async def _fake_orch(
        symbol: str, provider: str = "gemini", model: str | None = None, **_kwargs: Any
    ) -> dict[str, Any]:
        called_models.append((symbol, provider, model))
        return {
            "symbol": symbol,
            "sector_name": "Information Technology",
            "provider": provider,
            "model": model or "gemini-4-argon",
            "consensus_bias": "Bullish",
            "consensus_confidence": 85,
            "executive_summary": "### Live Synthesis\n- Strong semiconductor demand.",
            "vote_breakdown": {"technical": "Bullish", "fundamental": "Bullish", "macro": "Neutral", "risk": "Bullish"},
            "outputs": [
                {
                    "analyst_role": "technical",
                    "directional_bias": "Bullish",
                    "confidence_score": 85,
                    "trend_status": "Continuation",
                    "summary_headline": "Tech breakout",
                    "markdown_output": "Live Gemini 4 Argon report.",
                    "structured_metrics": {},
                }
            ],
            "news_sources": [],
            "fallback_warning": None,
        }

    monkeypatch.setattr("backend.api.v1.research.run_sector_committee_orchestration", _fake_orch)
    resp_xlk = client.post("/api/v1/research/sectors/XLK/committee/refresh?provider=gemini&model=gemini-4-argon")
    assert resp_xlk.status_code == 200
    assert called_models == [("XLK", "gemini", "gemini-4-argon")]
    body_xlk = resp_xlk.json()
    assert body_xlk["model"] == "gemini-4-argon"
    assert body_xlk["vote_breakdown"]["bullish"] == 3
    assert body_xlk["vote_breakdown"]["neutral"] == 1
    assert body_xlk["vote_breakdown"]["bearish"] == 0


def test_sector_news_feed_limit_vs_prompt_limit(
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """SC-09: UI committee payload fetches up to sector_news_feed_limit while LLM context uses prompt limit."""
    requested_limits: list[int] = []

    def _capture_rss(ticker: str, limit: int = 5, **_kwargs: Any) -> list[dict[str, Any]]:
        requested_limits.append(limit)
        return [
            {
                "title": f"{ticker} Headline {i + 1}",
                "url": f"https://finance.yahoo.com/news/{i + 1}",
                "publisher": "Yahoo Finance",
                "published_at": "Fri, 04 Dec 2026",
            }
            for i in range(min(limit, 17))
        ]

    monkeypatch.setattr("backend.services.rss_service.fetch_sector_rss_news", _capture_rss)
    settings = get_settings()

    payload = get_latest_sector_committee_payload(db_session, symbol="XLK", user_id=1)
    assert requested_limits[-1] == settings.sector_news_feed_limit
    assert len(payload["news_sources"]) == 17

    ctx = build_sector_committee_context(db_session, symbol="XLK", user_id=1)
    assert requested_limits[-1] == settings.sector_news_prompt_limit
    assert len(ctx["news_items"]) == settings.sector_news_prompt_limit


def test_normalize_vote_breakdown_handles_role_map_and_numeric_counts() -> None:
    """Verify normalize_vote_breakdown tallies role strings and preserves existing numeric counts."""
    role_map = {"technical": "Bullish", "fundamental": "Bearish", "macro": "Neutral", "risk": "Bearish"}
    res = normalize_vote_breakdown(role_map, [])
    assert res["bullish"] == 1
    assert res["neutral"] == 1
    assert res["bearish"] == 2
    assert res["technical"] == "Bullish"


def test_hkd_currency_conversion_differs_from_usd_when_exchange_rates_lacks_hkd(
    db_session: Session,
    seed_test_data: dict[str, Any],
) -> None:
    """Verify HKD falls back to configured USD/HKD rate instead of 1.0 (= USD) when missing from exchange_rates."""
    from backend.repositories.market_repo import get_latest_fx_rates
    from backend.repositories.portfolio_repo import get_portfolio_4chart_overview

    rates = get_latest_fx_rates(db_session, base_currency="USD")
    assert rates["USD"] == 1.0
    assert rates["HKD"] > 7.0
    assert rates["HKD"] != rates["USD"]

    usd_overview = get_portfolio_4chart_overview(db_session, user_id=1, currency="USD")
    hkd_overview = get_portfolio_4chart_overview(db_session, user_id=1, currency="HKD")
    assert hkd_overview["kpis"]["totalPortfolio"] > usd_overview["kpis"]["totalPortfolio"] * 7.0


def test_portfolio_commentary_refresh_invokes_gemini_and_clears_stale_warning(
    client: TestClient,
    db_session: Session,
    seed_test_data: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """POST /api/v1/portfolio/overview/commentary/refresh invokes Gemini live and clears prior 402 banner."""
    import json
    from types import SimpleNamespace

    from backend.services.agent_orchestrator import _portfolio_commentary_cache

    client.cookies.set("alpha_sid", seed_test_data["session_sid"])
    _portfolio_commentary_cache.clear()

    # Seed stale failed 402 run
    now = datetime.now(timezone.utc)
    stale_402 = AgentCommitteeRun(
        user_id=1,
        symbol="XLB",
        provider="gemini",
        model="gemini-4-neon",
        consensus_bias="Neutral",
        consensus_confidence=50,
        executive_summary="Deterministic fallback.",
        created_at=now,
    )
    db_session.add(stale_402)
    db_session.flush()
    db_session.add(
        AgentAnalystOutput(
            run_id=stale_402.id,
            user_id=1,
            symbol="XLB",
            analyst_role="technical",
            directional_bias="Neutral",
            confidence_score=50,
            trend_status="Initiation",
            summary_headline="Fallback",
            markdown_output="Deterministic fallback.",
            structured_metrics={
                "fallback_warning": (
                    "Google Gemini credits depleted (402 RESOURCE_EXHAUSTED). Operating in deterministic fallback mode."
                )
            },
            created_at=now,
        )
    )
    db_session.commit()

    # Mock live Gemini response for Portfolio Overview AI Analysis
    live_json = json.dumps(
        {
            "technical": {"status": "Bullish", "bullets": ["Live Gemini technical breadth improving."]},
            "fundamental": {"status": "Favorable", "bullets": ["Live Gemini valuation cushion intact."]},
            "macro": {"status": "Stable", "bullets": ["Live Gemini FX & rate posture balanced."]},
            "risk": {"status": "Moderate", "bullets": ["Live Gemini margin buffer monitored."]},
        }
    )
    monkeypatch.setattr(
        "backend.services.agent_orchestrator.get_settings",
        lambda: SimpleNamespace(gemini_default_model="gemini-4-neon", gemini_api_key="test-key"),
    )
    monkeypatch.setattr(
        "backend.services.agent_orchestrator._call_gemini_sync",
        lambda *_a, **_k: SimpleNamespace(text=f"```json\n{live_json}\n```"),
    )

    resp = client.post("/api/v1/portfolio/overview/commentary/refresh?currency=SGD&date=2026-03-31")
    assert resp.status_code == 200
    body = resp.json()
    assert body["fallback_warning"] is None
    assert "Live Gemini technical breadth improving." in body["commentaries"]["technical"]["content"]

    # Subsequent GET /api/v1/portfolio/overview also has fallback_warning cleared
    ov = client.get("/api/v1/portfolio/overview?currency=SGD&date=2026-03-31")
    assert ov.status_code == 200
    assert ov.json().get("fallback_warning") is None


def test_portfolio_commentary_refresh_surfaces_429_spend_cap_on_failure(
    client: TestClient,
    seed_test_data: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """When live Gemini fails with 429 spend cap during refresh, return deterministic bullets + 429 warning."""
    from types import SimpleNamespace

    from backend.services.agent_orchestrator import _portfolio_commentary_cache

    client.cookies.set("alpha_sid", seed_test_data["session_sid"])
    _portfolio_commentary_cache.clear()

    def _raise_spend_cap(*_a: Any, **_k: Any) -> Any:
        raise RuntimeError(
            "429 RESOURCE_EXHAUSTED: Your project has exceeded its monthly spending cap at https://ai.studio/spend"
        )

    monkeypatch.setattr(
        "backend.services.agent_orchestrator.get_settings",
        lambda: SimpleNamespace(gemini_default_model="gemini-4-neon", gemini_api_key="test-key"),
    )
    monkeypatch.setattr("backend.services.agent_orchestrator._call_gemini_sync", _raise_spend_cap)

    resp = client.post("/api/v1/portfolio/overview/commentary/refresh?currency=SGD&date=2026-03-31")
    assert resp.status_code == 200
    body = resp.json()
    assert body["fallback_warning"] is not None
    assert "429" in body["fallback_warning"]
    assert "monthly spending cap" in body["fallback_warning"].lower()
    assert "402" not in body["fallback_warning"]
