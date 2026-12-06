# Epic 1.1.2 — Scope Document

**Branch:** `1.1.2`  
**Status:** Finalized (Awaiting Sign-off)  
**Updated:** 2026-12-04

---

## Item 1: Google Gemini `429` Monthly Spending Cap Classification & Link Routing

### Issue Description
On `2026-12-01`, `alpha-insight-web-prod` logged `429 RESOURCE_EXHAUSTED` from Google Gemini (`Your project has exceeded its monthly spending cap. Please go to AI Studio at https://ai.studio/spend...`), but the UI displayed `Google Gemini credits depleted (402 RESOURCE_EXHAUSTED)` linking to `https://ai.studio/projects`.

### Scope of Change
- **`backend/services/agent_orchestrator.py`**: Extract `_classify_gemini_fallback_warning(err_str)` with explicit precedence: spend cap (`429` + `spend(ing) cap`) → depleted credits (`402` / prepayment credits) → invalid key (`401` / `API_KEY_INVALID`) → rate limit / quota (`429` / `RATE_LIMIT` / generic `RESOURCE_EXHAUSTED`) → generic provider error.
- **`frontend/src/components/common/ProviderFallbackBanner.tsx`**: Add `VITE_AI_STUDIO_SPEND_CAP_URL` (default `https://ai.studio/spend`) and `isSpendCapWarning(warning)`; render `"Manage Spend Cap ↗"` linking to `https://ai.studio/spend` for spend-cap warnings, `"Manage Billing & Credits ↗"` (`https://ai.studio/projects`) for `402`/quota notices, and no link for transport errors.

---

## Item 2: Portfolio Overview — Chart 1 `Portfolio Size` Value Rectification

### Issue Description
On `2026-12-04`, the top KPI card **TOTAL PORTFOLIO** displays **`SGD 482,056`** (sum of active holdings market value), while **Chart 1 (`Portfolio Size, Capital & Margin`)** displays **`SGD 852,535.84`** (`total_capital + position_market_value + realized_pnl`).

### Scope of Change
- **`backend/repositories/portfolio_repo.py`**:
  - In `get_portfolio_dashboard`, aggregate FX-converted `s.position_market_value` per date into `perf_series` as `"positionMarketValue"`.
  - In `get_portfolio_4chart_overview`, compute `chart1_portfolio_capital_margin[].portfolioSize` and `portfolioSizePct` from `pt["positionMarketValue"]` (falling back to `pt["totalEquity"]` only when `positionMarketValue` is absent).

---

## Item 3: Portfolio Overview — Label Chart 3 Consistently

### Scope of Change
- **`frontend/src/components/portfolio/PortfolioOverview.tsx`**: Rename the bottom-left chart heading from `Asset & Currency Exposure Distribution` to **`Chart 3: Asset & Currency Exposure Distribution`**.

---

## Item 4: Portfolio Overview — Replace Daily PnL & Drawdown Chart with GICS Sector Performance Heatmap

### Scope of Change
- **Delete** the `"Daily PnL & High-Water Mark Drawdown"` chart card and unused `chart4Series` / `chart4Stats` logic from `frontend/src/components/portfolio/PortfolioOverview.tsx`.
- **Extract shared component** `frontend/src/components/research/GicsSectorTreemap.tsx` (reused by both `IndustrySectorView.tsx` and `PortfolioOverview.tsx`).
- **Embed in Portfolio Overview (bottom-right slot)**:
  - Header: **`Chart 4: GICS Sector Performance Heatmap`** with `SPY` benchmark return pill (`SPY: +X.XX%`).
  - Visualization: **Treemap** layout, **sorted by Return** (descending), display-only tiles with native hover `title` tooltip.
  - Horizon toggle: **`1D`, `1W`, `1M`, `3M`, `6M`, `1Y`**, defaulting to **`1D`**.
- Keep `chart4_daily_pnl_drawdown` in the backend `GET /api/v1/portfolio/overview` payload for backward compatibility with backend accounting tests and KPI `dayPnL`.

---

## Item 5: By Industry / Sector — Option C (Automatic Baseline + Discretionary AI Analysis)

### Confirmed Design Decisions
1. **Intentional 08:00 SGT Quantitative Baseline (`$0` LLM Cost)**:
   - `run_sector_research.py` explicitly generates the deterministic quantitative baseline with `provider="deterministic"` and `model="quantitative-baseline"` (no LLM call, no `fallback_warning`).
   - Intentional baseline runs display a quiet neutral **`Quantitative Baseline`** badge on the Sector Committee card and **never** trigger the amber `AI Provider Service Notice` banner on Sector Research or Portfolio Overview.
   - The amber `ProviderFallbackBanner` is reserved strictly for actual LLM call failures during an explicit AI Analysis run.
2. **Discretionary Model Selector + `AI Analysis` Button**:
   - Add a model dropdown (`GET /api/v1/committee/models`, defaulting to `gemini-4-neon`) next to the `AI Analysis` button in `IndustrySectorView.tsx`.
   - Clicking `AI Analysis` dispatches `POST /api/v1/research/sectors/{symbol}/committee/refresh?provider=<p>&model=<m>` using the chosen model.
3. **1 Live AI Run per Sector per Day**:
   - Scope quota checking in `backend/api/v1/research.py` and `backend/repositories/committee_repo.py` strictly to `AgentCommitteeRun.symbol == clean_sym`.
   - Exclude intentional baseline runs (`provider == "deterministic"` / `model == "quantitative-baseline"`) and failed fallback runs from consuming the 1/day quota.
   - Once 1 live AI run succeeds for a sector today, `daily_quota_reached` becomes `True` for that sector only (locking the button as `Analyzed Today (1/day)` for that sector while keeping other sectors unlocked).
4. **Vote Breakdown & Markdown Formatting**:
   - Normalize `vote_breakdown` counts (`bullish`, `neutral`, `bearish`) so the card displays real specialist vote counts instead of `0 / 0 / 0`.
   - Render `executive_summary` and specialist `report_content` using the shared `<RichMarkdown />` component from `frontend/src/design-system` (matching Stock Analysis and Macroeconomics).

---

## Item 6: By Industry / Sector — Cited Sector News & Feed Pagination

### Scope of Change
- **`backend/config.py`**: Add `sector_news_feed_limit: int = Field(default=25, alias="SECTOR_NEWS_FEED_LIMIT")` and `sector_news_prompt_limit: int = Field(default=5, alias="SECTOR_NEWS_PROMPT_LIMIT")`.
- **`backend/repositories/committee_repo.py`**: Fetch up to `settings.sector_news_feed_limit` (default `25`) Yahoo Finance RSS items in `get_latest_sector_committee_payload` (Yahoo Finance RSS returns ~15–20 articles per sector ETF) while keeping `settings.sector_news_prompt_limit` (`5`) in `build_sector_committee_context`.
- **`frontend/src/components/research/IndustrySectorView.tsx`**: Paginate `Cited Sector News & Feed` at **5 items per page** with **Previous / Next** buttons and `Page X of Y • N articles` status, resetting to page 1 when switching sectors.

---

## Out of Scope
- Database schema changes or Alembic migrations.
- Mounting `GEMINI_API_KEY` on `alpha-insight-daily-job-prod` / `-dev` (not needed under Option C since 08:00 SGT runs remain intentionally deterministic).
- External paid news APIs beyond Yahoo Finance RSS.

---

## Success Criteria
| ID | Criterion | Verification |
| --- | --- | --- |
| **SC-01** | `429 RESOURCE_EXHAUSTED` with `"monthly spending cap"` produces a `429` spend-cap warning (not `402`). | Backend pytest (`test_gemini_fallback_resilience.py`). |
| **SC-02** | `402 RESOURCE_EXHAUSTED` produces `402` credits-depleted warning; generic `429`/`RATE_LIMIT` produces `429` rate-limit warning. | Backend pytest (`test_gemini_fallback_resilience.py`). |
| **SC-03** | `ProviderFallbackBanner` routes spend-cap warnings to `https://ai.studio/spend` (`Manage Spend Cap ↗`), `402`/quota warnings to `https://ai.studio/projects`, and omits links for transport errors. | Frontend Vitest (`provider_fallback_banner.test.tsx`). |
| **SC-04** | Chart 1 `portfolioSize` uses FX-converted `position_market_value` per date and aligns with `TOTAL PORTFOLIO`. | Backend pytest (`test_portfolio_overview.py`). |
| **SC-05** | Portfolio Overview bottom-left card header renders `Chart 3: Asset & Currency Exposure Distribution`. | Frontend Vitest (`epic_1_1_2.test.tsx`, `epic_0_3_subapps.test.tsx`). |
| **SC-06** | `Daily PnL & High-Water Mark Drawdown` is replaced by shared `GicsSectorTreemap` (`Chart 4: GICS Sector Performance Heatmap`, Treemap, sorted by Return desc, display-only tiles with native hover title, `1D..1Y` toggle defaulting to `1D`). | Frontend Vitest (`epic_1_1_2.test.tsx`). |
| **SC-07** | Daily batch `run_sector_research.py` persists `provider="deterministic"` / `model="quantitative-baseline"` with no `fallback_warning`, no amber banner on Portfolio Overview or Sector Research, and a neutral `Quantitative Baseline` badge. | Backend pytest (`test_epic_1_1_2.py`) & Frontend Vitest (`epic_1_1_2.test.tsx`). |
| **SC-08** | Model dropdown next to `AI Analysis` loads `/api/v1/committee/models`; 1/day quota is per-sector and counts only live non-baseline, non-fallback AI runs; vote counts render accurately; synthesis renders formatted Markdown via `RichMarkdown`. | Backend pytest (`test_epic_1_1_2.py`) & Frontend Vitest (`epic_1_1_2.test.tsx`, updated `epic_1_1.test.tsx`). |
| **SC-09** | `Cited Sector News & Feed` fetches up to 25 RSS items and paginates 5 per page with Previous/Next controls and page reset on sector change. | Backend pytest (`test_epic_1_1_2.py`) & Frontend Vitest (`epic_1_1_2.test.tsx`). |
