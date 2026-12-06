# Epic 1.1.2 — Implementation Plan

**Branch:** `1.1.2`  
**Scope Reference:** `Epics/1.1.2/SCOPE.md`

---

## Technical Scope

### 1. Backend: Configuration (`backend/config.py`)
- Add `sector_news_feed_limit: int = Field(default=25, alias="SECTOR_NEWS_FEED_LIMIT")`.
- Add `sector_news_prompt_limit: int = Field(default=5, alias="SECTOR_NEWS_PROMPT_LIMIT")`.

### 2. Backend: Gemini Classification & Deterministic Baseline (`backend/services/agent_orchestrator.py`, `run_sector_research.py`)
- Add `_classify_gemini_fallback_warning(err_str: str) -> str` distinguishing:
  1. `429` monthly spending cap (`"spending cap"` / `"spend cap"`)
  2. `402` depleted credits (`"402"` / `"prepayment credits"` / `"credits are depleted"`)
  3. `401` invalid key (`"401"` / `"API_KEY_INVALID"`)
  4. `429` rate limit / quota (`"429"` / `"RATE_LIMIT"` / `"RESOURCE_EXHAUSTED"`)
  5. Generic provider error (trailing duplicate period stripped)
- Add constants `BASELINE_PROVIDER = "deterministic"` and `BASELINE_MODEL = "quantitative-baseline"`.
- In `run_sector_committee_orchestration`: when `clean_provider == BASELINE_PROVIDER`, generate the 4 deterministic role reports + deterministic executive summary directly **without** setting `fallback_warning` and **without** calling Gemini/Kimi, returning `provider="deterministic"`, `model="quantitative-baseline"`, `fallback_warning=None`.
- Update `resolve_latest_fallback_warning(db, user_id)` so intentional baseline runs (`provider == "deterministic"` or `model == "quantitative-baseline"`) are skipped/ignored when scanning for active provider errors on Portfolio Overview (checking the latest non-baseline run, or returning `None` if no failed LLM run occurred).
- Update `run_sector_research.py` to invoke `run_sector_committee_orchestration(..., provider="deterministic", model="quantitative-baseline")` for the 08:00 SGT daily baseline run.

### 3. Backend: Chart 1 `portfolioSize` Fix (`backend/repositories/portfolio_repo.py`)
- In `get_portfolio_dashboard` (`perf_series` loop): sum FX-converted `s.position_market_value` per date into `"positionMarketValue"`.
- In `get_portfolio_4chart_overview` (Chart 1 loop): compute `portfolioSize` and `portfolioSizePct` from `pt["positionMarketValue"]` (falling back to `pt["totalEquity"]` only if absent). Keep `chart4_daily_pnl_drawdown` in the payload for backward compatibility.

### 4. Backend: Per-Sector Live Quota, Vote Counts, Fallback Warning & RSS Limit (`backend/repositories/committee_repo.py`, `backend/api/v1/research.py`)
- In `committee_repo.py`:
  - Add `is_baseline_committee_run(run_row) -> bool` (`provider == "deterministic"` or `model == "quantitative-baseline"`).
  - Add `extract_run_fallback_warning(run_row, output_rows) -> Optional[str]` (returns `None` for intentional baseline runs; returns persisted `fallback_warning` or neutral notice for failed live runs).
  - Add `normalize_vote_breakdown(vote_breakdown, output_rows) -> dict[str, Any]` preserving per-role bias entries while adding integer `bullish`, `neutral`, and `bearish` counts.
  - Add `find_today_live_sector_run(db, symbol)` returning today's latest **live, non-baseline, non-fallback** `AgentCommitteeRun` strictly for `symbol`.
  - In `get_latest_sector_committee_payload`:
    - Fetch `fetch_sector_rss_news(clean_sym, limit=settings.sector_news_feed_limit)`.
    - Populate `fallback_warning` from `extract_run_fallback_warning(target_run, output_rows)`.
    - Set `daily_quota_reached = find_today_live_sector_run(db, clean_sym) is not None`.
    - Populate normalized `vote_breakdown`.
  - In `build_sector_committee_context`: fetch `settings.sector_news_prompt_limit` items for LLM prompts.
- In `backend/api/v1/research.py` (`refresh_sector_committee`):
  - Replace the unscoped global `existing_today_run` query with `find_today_live_sector_run(db, clean_sym)` so the 1/day quota applies strictly per sector and only after a live non-fallback AI run succeeds today.

### 5. Frontend: Spend-Cap Link Routing (`frontend/src/components/common/ProviderFallbackBanner.tsx`)
- Add `AI_STUDIO_SPEND_CAP_URL` (`VITE_AI_STUDIO_SPEND_CAP_URL || 'https://ai.studio/spend'`) and `isSpendCapWarning(warning)`.
- Route spend-cap notices to `AI_STUDIO_SPEND_CAP_URL` with label `"Manage Spend Cap ↗"`; keep `AI_STUDIO_BILLING_URL` (`https://ai.studio/projects`) for `402`/quota notices; omit link for transport disconnects.

### 6. Frontend: Shared GICS Sector Treemap (`frontend/src/components/research/GicsSectorTreemap.tsx`)
- Extract `GICS_SECTORS`, `SECTOR_HORIZONS`, `QUADRANT_PRIORITY`, `getHeatColorClass`, `buildTreemapRows`, and `<GicsSectorTreemap />` from `IndustrySectorView.tsx`.
- Support `interactive` mode (selectable tiles with click handler, used by `IndustrySectorView.tsx`) and `compact` display-only mode (native `title` hover tooltip, used by `PortfolioOverview.tsx`).

### 7. Frontend: Portfolio Overview (`frontend/src/components/portfolio/PortfolioOverview.tsx`)
- Update Chart 3 heading to `Chart 3: Asset & Currency Exposure Distribution`.
- Delete `Daily PnL & High-Water Mark Drawdown` chart and unused `chart4Series` / `chart4Stats` logic.
- Render `Chart 4: GICS Sector Performance Heatmap` in the bottom-right slot using `<GicsSectorTreemap sectors={sectorPerf?.sectors || []} sortBy="return" compact />` with `SPY` return badge and `1D / 1W / 1M / 3M / 6M / 1Y` toggle defaulting to `1D`.

### 8. Frontend: Industry Sector View (`frontend/src/components/research/IndustrySectorView.tsx`)
- Load available models via `apiClient.getCommitteeModels()` (default `gemini-4-neon`) and render an `Agent Model` dropdown directly next to the `AI Analysis` button.
- Pass the chosen `provider` and `model` to `apiClient.refreshSectorCommittee(selectedTicker, provider, model)`.
- Compute `isRunToday` strictly from `Boolean(committeeData?.daily_quota_reached)` so 08:00 SGT baseline runs never lock the button.
- Display a quiet neutral **`Quantitative Baseline`** badge when `committeeData.provider === 'deterministic'` or `committeeData.model === 'quantitative-baseline'`; render the active model ID otherwise.
- Compute accurate `Bullish / Neutral / Bearish` vote counts from `vote_breakdown`.
- Render `executive_summary` and specialist `report_content` using `<RichMarkdown />` from `frontend/src/design-system`.
- Add 5-per-page pagination (`NEWS_PAGE_SIZE = 5`) with `Previous / Next` controls and `Page X of Y • N articles` indicator in `Cited Sector News & Feed`, resetting to page 1 on `selectedTicker` change.

### 9. Automated Tests
- **Backend**:
  - Extend `tests/backend/test_gemini_fallback_resilience.py` (SC-01, SC-02, baseline ignored by `resolve_latest_fallback_warning`).
  - Update `tests/backend/test_portfolio_overview.py` (SC-04).
  - Add `tests/backend/test_epic_1_1_2.py` (SC-07, SC-08, SC-09).
- **Frontend**:
  - Extend `tests/frontend/provider_fallback_banner.test.tsx` (SC-03).
  - Update `tests/frontend/epic_0_3_subapps.test.tsx` (SC-05, SC-06) and `tests/frontend/epic_1_1.test.tsx` (model dropdown re-introduced per Epic 1.1.2).
  - Add `tests/frontend/epic_1_1_2.test.tsx` (SC-05, SC-06, SC-07, SC-08, SC-09).

---

## Skill Allocation
- `logic-generator`: Implement backend & frontend changes and automated tests.
- `deterministic-resolver`: Run Fast Targeted Gate during implementation, followed by Full CI-Parity Gate (`ruff check .`, `ruff format --check .`, `mypy .`, `tsc --noEmit && vite build`, `pytest`, `vitest`) prior to push/PR.
