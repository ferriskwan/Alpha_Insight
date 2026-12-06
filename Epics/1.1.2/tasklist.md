# Epic 1.1.2 — Tasklist

**Branch:** `1.1.2`  
**Execution Mode:** Single-Engineering Thread Mode  
**Plan Reference:** `Epics/1.1.2/IMPLEMENTATION_PLAN.md`

---

- [x] **Task 1: Backend Config, Gemini `429` Spend-Cap Classifier & Intentional Baseline Mode**
  - Added `sector_news_feed_limit` (`25`) and `sector_news_prompt_limit` (`5`) in `backend/config.py`.
  - Added `BASELINE_PROVIDER`, `BASELINE_MODEL`, and `_classify_gemini_fallback_warning` in `backend/services/agent_orchestrator.py`.
  - Short-circuited intentional baseline inside `_invoke_llm_text` with `fallback_warning = None`; excluded intentional baseline runs from `resolve_latest_fallback_warning`.
  - Updated `run_sector_research.py` to execute the 08:00 SGT daily job in `deterministic` / `quantitative-baseline` mode.
- [x] **Task 2: Backend Chart 1 `Portfolio Size` Fix (`position_market_value`)**
  - Exposed FX-converted `positionMarketValue` per date in `get_portfolio_dashboard` (`backend/repositories/portfolio_repo.py`).
  - Updated `get_portfolio_4chart_overview` Chart 1 `portfolioSize` & `portfolioSizePct` to use `positionMarketValue`.
- [x] **Task 3: Backend Sector Committee Per-Sector Live Quota, Vote Counts, Fallback Warning & RSS Limit**
  - Added `is_baseline_committee_run`, `extract_run_fallback_warning`, `normalize_vote_breakdown`, and `find_today_live_sector_run` in `backend/repositories/committee_repo.py`.
  - Updated `get_latest_sector_committee_payload` to fetch `settings.sector_news_feed_limit` RSS headlines, populate `fallback_warning`, normalize vote counts, and compute per-sector live `daily_quota_reached`.
  - Updated `refresh_sector_committee` in `backend/api/v1/research.py` to enforce 1 live AI run per sector per day.
- [x] **Task 4: Frontend `ProviderFallbackBanner` Spend-Cap Routing & Shared `GicsSectorTreemap`**
  - Updated `frontend/src/components/common/ProviderFallbackBanner.tsx` to route spend-cap notices to `VITE_AI_STUDIO_SPEND_CAP_URL` (`https://ai.studio/spend`, `Manage Spend Cap ↗`).
  - Extracted shared `frontend/src/components/research/GicsSectorTreemap.tsx` consumed by both `IndustrySectorView.tsx` and `PortfolioOverview.tsx`.
- [x] **Task 5: Frontend `PortfolioOverview` & `IndustrySectorView` Updates**
  - Renamed Chart 3 heading to `Chart 3: Asset & Currency Exposure Distribution`, deleted `Daily PnL & High-Water Mark Drawdown`, and embedded `Chart 4: GICS Sector Performance Heatmap` (Treemap sorted by Return desc, display-only tiles with native tooltips, `1D..1Y` toggle defaulting to `1D`) in `frontend/src/components/portfolio/PortfolioOverview.tsx`.
  - Added `Agent Model` dropdown next to `AI Analysis (1/day)`, quiet neutral `Quantitative Baseline` badge, accurate vote counts, `<RichMarkdown />` synthesis rendering, and 5-per-page pagination in `Cited Sector News & Feed` in `frontend/src/components/research/IndustrySectorView.tsx`.
- [x] **Task 6: Automated Tests, Full CI-Parity Gate & Walkthrough**
  - Updated & added backend and frontend tests covering SC-01 through SC-09.
  - Full CI-Parity Gate passed: Ruff (`0` issues, `163` files formatted), Mypy (`93` files, `0` issues), `tsc --noEmit && vite build` (`0` errors), Pytest (`150 passed`), Vitest (`22 files, 131 passed`).
  - Authored `Epics/1.1.2/WALKTHROUGH.md`.
