# Product Requirements Document (PRD) — Epic 1.2: AI Analysis Cost Optimization (Option B)

**Project**: `Alpha_Insight`  
**Milestone**: Epic 1.2  
**Status**: Approved (Signed off by user)  
**Scope Classification**: `[SCOPE: MAJOR_ARCHITECTURAL]` (Alembic schema migration for token telemetry columns + `public.sysvalue` seed keys, backend AI orchestration/prompt/repository changes, and frontend UI controls/badges)

---

## 1. Objective

Reduce LLM token consumption and API cost across all live AI analysis workflows in `Alpha_Insight` without changing the 4-Analyst Committee architecture or losing material analytical content.

Specifically, Epic 1.2 implements **Option B**:
1. **Runtime-Tunable AI Cost Configuration**: Store AI cost-control parameters in `public.sysvalue` (editable live in `Admin -> RefDataEditor` with automatic `audit_log` diff tracking) with typed fallback defaults in `backend/config.py`.
2. **Prompt-Level Length Discipline, Thinking Budgets & Safety Ceilings**: Instruct models to size outputs concisely, bound hidden reasoning (`thinking_config`) on non-research roles, and set generous `max_output_tokens` safety ceilings with `MAX_TOKENS` truncation logging.
3. **Selective Google Search Grounding**: Remove unnecessary live web search calls from quantitative/deterministic roles and reuse fresh stored macro runs.
4. **Input Payload & Chat Context Compaction**: Eliminate redundant pretty-printed JSON indentation, role-filter historical outputs, drop raw candle arrays from prompts, prune `displayedContext` in chat, and enforce a sliding turn window.
5. **Headline-Only Executive Summary**: Feed only each specialist's structured header (`directional_bias`, `confidence_score`, `trend_status`, `summary_headline`) into the Stock Committee `executive_summary` call instead of re-ingesting all four full Markdown reports.
6. **2-Tier Model Routing**: Default to `gemini-4-hydrogen` (Fast tier) for quantitative narration, summarization, portfolio commentary, and chat, while reserving `gemini-4-neon` (Deep tier, overridable via the UI model dropdown) for search-grounded `fundamental` and `macro` research.
7. **Daily Reuse Guard with Explicit Force Refresh**: Reuse today's live run by default for Stock Committee and Macroeconomics runs, with an explicit `force_refresh` flag and UI control when a user intentionally wants a fresh run on the same day.
8. **Token Usage Telemetry & UI Badge**: Capture `usage_metadata` (`prompt_tokens`, `output_tokens`, `thinking_tokens`, `total_tokens`) from every LLM call, persist totals on `agent_committee_runs` and `agent_analyst_outputs`, and display a compact token badge in the run header.

---

## 2. Current State Analysis

| Endpoint / Workflow | Calls per Trigger | Search Grounding | Default Model | Current Gaps |
| :--- | :--- | :--- | :--- | :--- |
| `POST /api/v1/committee/run` | 5 | 2 (`fundamental`, `macro`) | `gemini-4-neon` | Full 4-report markdown re-ingested into `executive_summary`; 15 historical rows duplicated across all 5 prompts; `recent_candles` included; no daily reuse guard; no token caps |
| `POST /api/v1/research/sectors/{sym}/committee/refresh` | 5 | 4 (all 4 analysts) | `gemini-4-neon` | Search grounding enabled on `technical` and `risk`; no token caps or model tiering |
| `POST /api/v1/committee/macro/run` | 3 | 3 (all 3 tabs) | `gemini-4-neon` | No daily reuse guard; no token caps |
| `POST /api/v1/committee/chat` | 1 / message | 0 | `gemini-4-neon` | Full `analystOutputs` (including `structured_metrics`) + full history re-sent on every turn |
| `POST /api/v1/portfolio/overview/commentary/refresh` | 1 | 0 | `gemini-4-neon` | Uses Deep model instead of Fast tier; no token cap |
| `POST /api/analyze` | 1 (+ PNG) | 1 (always on) | `gemini-4-neon` | Search grounding always enabled even when `newsScan` and `secularIndustry` are disabled |

---

## 3. Functional Requirements

### 3.1 Hybrid Configuration Storage (`public.sysvalue` + `backend/config.py`)

Create a centralized AI config resolver (e.g., `get_ai_runtime_config(db)`) that reads overrides from `public.sysvalue` and falls back to `backend/config.py` defaults when a row is absent (such as in unit tests or fresh databases).

| `sysvalue.name` | `type` | Default Value | Description |
| :--- | :--- | :--- | :--- |
| `AI_FAST_MODEL` | `STRING` | `gemini-4-hydrogen` | Model used for Fast-tier roles (`technical`, `risk`, `executive_summary`, `portfolio_commentary`, `chat`) |
| `AI_DEEP_MODEL` | `STRING` | `gemini-4-neon` | Default model used for Deep-tier roles (`fundamental`, `macro`, `macro_us`, `macro_apac`, `macro_secular`) |
| `AI_MAX_OUTPUT_TOKENS_SPECIALIST` | `NUMBER` | `1500` | Safety ceiling (`max_output_tokens`) for specialist analyst calls |
| `AI_MAX_OUTPUT_TOKENS_SUMMARY` | `NUMBER` | `900` | Safety ceiling (`max_output_tokens`) for `executive_summary` and `portfolio_commentary` |
| `AI_MAX_OUTPUT_TOKENS_CHAT` | `NUMBER` | `1000` | Safety ceiling (`max_output_tokens`) for contextual chat replies |
| `AI_THINKING_BUDGET_FAST` | `NUMBER` | `256` | `thinking_budget` for Fast-tier calls (`0` disables thinking where supported by the model) |
| `AI_THINKING_BUDGET_DEEP` | `NUMBER` | `1024` | `thinking_budget` for Deep-tier research calls |
| `AI_MACRO_CACHE_TTL_HOURS` | `NUMBER` | `24` | Max age (hours) of a stored `MACRO` run before Stock Committee `macro` re-enables live search grounding |
| `AI_CHAT_MAX_TURNS` | `NUMBER` | `8` | Maximum recent chat turns (user + assistant messages) included in the chat prompt |
| `AI_DAILY_REUSE_ENABLED` | `STRING` | `true` | Enables same-day live run reuse for Stock Committee and Macroeconomics endpoints |

- Secrets (`GEMINI_API_KEY`, `KIMI_API_KEY`) and transport parameters (`GEMINI_HTTP_TIMEOUT_SECONDS`, `GEMINI_TRANSIENT_MAX_RETRIES`, `GEMINI_RETRY_BACKOFF_SECONDS`) remain exclusively in `.env` / Secret Manager -> `backend/config.py`.
- Alembic migration `0012` seeds the `AI_*` rows in `public.sysvalue` idempotently (`ON CONFLICT DO NOTHING`) so administrators can immediately edit them in `Admin -> RefDataEditor`.

### 3.2 Prompt Length Discipline, Thinking Budgets & Safety Ceilings

- **Prompt-Level Sizing**: Update prompts in `backend/services/prompt_builder.py` to include explicit conciseness rules so the model plans its output naturally and finishes without truncation:
  - Specialist prompts (`technical`, `fundamental`, `macro`, `risk`, sector specialists): max 2–3 concise bullets per section; target ~250–350 words; prioritize material numeric levels, catalysts, and citations over filler prose.
  - `executive_summary`: 1 sentence per analyst + max 3 bullets for consensus/divergences; target ~150–200 words.
  - `contextual_chat`: concise factual answers grounded in displayed screen metrics.
- **API Generation Config (`_call_gemini_sync`)**:
  - Accept `max_output_tokens: Optional[int]` and `thinking_budget: Optional[int]`.
  - Pass `max_output_tokens` and `thinking_config=types.ThinkingConfig(thinking_budget=...)` (gracefully omitting `thinking_config` if a selected model or SDK version rejects it).
  - Inspect `candidate.finish_reason`; log a warning if `finish_reason` indicates `MAX_TOKENS` truncation so ceilings can be tuned in `sysvalue`.

### 3.3 Two-Tier Model Routing

| Role / Workflow | Tier | Resolved Model (Default Gemini) | User Dropdown Override Behavior |
| :--- | :--- | :--- | :--- |
| `fundamental`, `macro`, `macro_us`, `macro_apac`, `macro_secular` | **Deep** | `AI_DEEP_MODEL` (`gemini-4-neon`) | Uses user-selected model from UI dropdown |
| `technical`, `risk`, `executive_summary`, `portfolio_commentary`, `chat` | **Fast** | `AI_FAST_MODEL` (`gemini-4-hydrogen`) | Uses `AI_FAST_MODEL` when provider is `gemini`; if user explicitly selects `kimi` (e.g., `kimi-k2-0711-preview`), all roles use the selected Kimi model |
| Deterministic Baseline (`run_sector_research.py`) | **Baseline** | `quantitative-baseline` | Unchanged (0 LLM calls) |

- Update `get_supported_models()` metadata labels to clarify tier defaults without breaking existing `id` or `provider` fields.

### 3.4 Selective Google Search Grounding

- **Sector Committee** (`run_sector_committee_orchestration`):
  - `technical`: `use_search_grounding=False` (uses pre-computed returns, RS score, rotation quadrant).
  - `risk`: `use_search_grounding=False` (uses sector weights, returns, concentration metrics).
  - `fundamental` and `macro`: `use_search_grounding=True` only when `news_items` is empty; when Yahoo Finance RSS headlines are already supplied (`len(news_items) > 0`), set `use_search_grounding=False`.
- **Stock Committee** (`run_committee_orchestration`):
  - `technical` and `risk`: `use_search_grounding=False` (already false).
  - `fundamental`: `use_search_grounding=True`.
  - `macro`: check timestamp of latest non-baseline, non-fallback `MACRO` run in `agent_committee_runs`. If it is within `AI_MACRO_CACHE_TTL_HOURS`, set `use_search_grounding=False` and instruct the prompt to synthesize from the injected `latest_stored_macro_outputs` + DB macro/FX/sector data. Otherwise set `use_search_grounding=True`.
- **Legacy `/api/analyze`**:
  - Enable `use_search_grounding=True` only if `newsScan` or `secularIndustry` (or `fundamental`) is enabled in `request.modules`; otherwise `False`.

### 3.5 Input Payload & Chat Context Compaction

1. **Compact JSON Serialization**: Replace `json.dumps(..., indent=2, default=str)` with `json.dumps(..., separators=(",", ":"), default=str)` across all prompt builders in `backend/services/prompt_builder.py`.
2. **Role-Filtered Historical Outputs**:
   - In `run_committee_orchestration`, filter `past_outputs` passed to each specialist so each role receives only its own prior outputs (up to `lookback_runs` rows) rather than all 5 roles × `lookback_runs` (reduces historical rows per run from 75 to ~15).
   - `executive_summary` receives only prior `executive_summary` outputs.
3. **Drop Redundant Raw Candle Arrays**:
   - Remove `recent_candles: series[-10:]` from `technical_context` in `backend/repositories/committee_repo.py` (pre-computed indicators, Fibonacci levels, ATR, and VWAP are already present, and the prompt forbids recalculating from raw price arrays).
4. **Headline-Only Stock Executive Summary**:
   - Update `build_executive_summary_prompt` and `run_committee_orchestration` so `four_outputs_map` passes only `directional_bias`, `confidence_score`, `trend_status`, and `summary_headline` for each of the 4 specialists (matching `build_sector_executive_summary_prompt`) instead of full `markdown_output`.
5. **Contextual Chat Pruning & Turn Window**:
   - Backend (`build_contextual_chat_prompt`): slice `messages` to the last `AI_CHAT_MAX_TURNS` messages and compact-serialize `displayed_context`.
   - Frontend (`AnalystCommitteeView.tsx`, `MacroeconomicsView.tsx`, `IndustrySectorView.tsx`): strip `structured_metrics`, raw candle arrays, and historical run lists from `displayedContext.data`, sending only active run metadata, consensus/votes, headlines, and concise summary/active-tab text.

### 3.6 Daily Reuse Guard with Explicit Force Refresh

- Generalize `find_today_live_sector_run` into a reusable repository helper `find_today_live_run(db, symbol)` that returns today's latest non-baseline, non-fallback `AgentCommitteeRun` for any symbol (including stock tickers and `"MACRO"`).
- **Stock Committee (`POST /api/v1/committee/run`)** and **Macroeconomics (`POST /api/v1/committee/macro/run`)**:
  - Add optional `force_refresh: bool = False` field to `CommitteeRunRequest` and `MacroAnalysisRunRequest`.
  - When `AI_DAILY_REUSE_ENABLED == "true"` and `force_refresh is False`, if `find_today_live_run` finds a run from today, return that persisted run immediately with `reused_today_run: true` and an informational notice (`reused_message`), consuming **0 LLM tokens**.
  - When `force_refresh is True`, execute a new live LLM run as normal.
- **UI Controls** (`AnalystCommitteeView.tsx`, `MacroeconomicsView.tsx`):
  - When a run already exists for today, show a compact **"Force Refresh"** checkbox/toggle next to the Run button (unchecked by default) and display a subtle paper-style notice when today's cached run is returned.

### 3.7 Token Usage Telemetry & UI Badge

- **Database Schema (Alembic migration `0012`)**:
  - Add nullable integer columns to `agent_committee_runs`:
    - `prompt_tokens` (`INTEGER`, nullable)
    - `output_tokens` (`INTEGER`, nullable)
    - `thinking_tokens` (`INTEGER`, nullable)
    - `total_tokens` (`INTEGER`, nullable)
  - Add nullable integer columns to `agent_analyst_outputs`:
    - `prompt_tokens` (`INTEGER`, nullable)
    - `output_tokens` (`INTEGER`, nullable)
    - `thinking_tokens` (`INTEGER`, nullable)
    - `total_tokens` (`INTEGER`, nullable)
    - `model_used` (`VARCHAR(64)`, nullable) — records the actual model used for that specific role (Fast vs Deep tier).
- **Backend Extraction**:
  - Extract `usage_metadata` (`prompt_token_count`, `candidates_token_count`, `thoughts_token_count`, `total_token_count`) from Gemini responses and `completion.usage` (`prompt_tokens`, `completion_tokens`, `total_tokens`) from Kimi responses.
  - Sum per-role token counts onto `AgentCommitteeRun` and log structured token usage per call.
  - Expose optional `token_usage: { prompt_tokens, output_tokens, thinking_tokens, total_tokens } | null` on `CommitteeRunSummaryResponse`, `CommitteeRunDetailResponse`, `MacroWorkbenchResponse`, `SectorCommitteeResponse`, and `AgentContextualChatResponse`.
- **UI Token Badge** (White Paper aesthetic: `#F8FAFC` background, `#E2E8F0` border, monospace `#475569` text):
  - Display a compact badge in the run header of `AnalystCommitteeView`, `MacroeconomicsView`, and `IndustrySectorView` when `total_tokens > 0` (e.g., `Tokens: 2,410 (in 1,620 / out 790)` with hover tooltip showing thinking tokens if present).
  - Historical runs created before migration `0012` (where token columns are `NULL`) omit the badge cleanly.

### 3.8 CI/CD Branch Promotion Policy (Pipeline Guard)

- Enforce a strict two-stage branch promotion rule in `.github/workflows/ci-gate.yml` via a `Tier 0: Branch Promotion Policy` (`branch-promotion-guard`) job on every `pull_request`:
  1. **Rule 1 (`local/feature -> dev` only)**: Code changes from local/feature branches can only be merged into `dev` (which triggers `deploy-dev.yml` to Cloud Run DEV).
  2. **Rule 2 (`dev -> main` only)**: The `main` branch (which triggers `deploy-prod.yml` to Cloud Run PROD) can only receive code changes from `dev`. Any PR targeting `main` from a non-`dev` head branch fails `Tier 0` with exit code `1`.

---

## 4. Architecture & Data Flow Constraints

- **Layering**: All DB reads/writes remain in `backend/repositories/`; all LLM calls remain in `backend/services/agent_orchestrator.py`; all prompt templates remain in `backend/services/prompt_builder.py`.
- **Backward Compatibility**: All new API request fields (`force_refresh`) and response fields (`token_usage`, `reused_today_run`, `reused_message`, `model_used`) are optional with safe defaults so existing clients and tests continue working.
- **No Hardcoding**: All token ceilings, thinking budgets, model tier IDs, cache TTLs, and chat turn limits resolve from `public.sysvalue` with `backend/config.py` fallbacks.
- **Shared DB Safety**: Migration `0012` uses additive `ALTER TABLE ... ADD COLUMN` statements and `INSERT ... ON CONFLICT DO NOTHING` for `sysvalue` seeds.

---

## 5. Success Criteria

### Functional & Cost Targets
1. **Token Reduction**: A full live Stock Committee run (`POST /api/v1/committee/run`) uses at least **50% fewer total tokens** (and lower cost via Fast-tier routing on 3/5 calls) compared to pre-Epic 1.2 baseline runs.
2. **Zero Unintended Truncation**: All 5 Stock Committee outputs, 5 Sector Committee outputs, 3 Macro outputs, and Portfolio Commentary JSON complete cleanly without `finish_reason == MAX_TOKENS` under default `sysvalue` settings.
3. **Selective Grounding Verified**:
   - Sector Committee `technical` and `risk` calls invoke Gemini with `use_search_grounding=False`.
   - Stock Committee `macro` invokes Gemini with `use_search_grounding=False` when a live `MACRO` run exists within `AI_MACRO_CACHE_TTL_HOURS`.
4. **Live Config Tunability**: Updating `AI_FAST_MODEL` or `AI_MAX_OUTPUT_TOKENS_SPECIALIST` in `Admin -> RefDataEditor` takes effect on the next AI run without restarting or redeploying the server, and records an entry in `audit_log`.
5. **Reuse Guard**: Calling `POST /api/v1/committee/run` or `POST /api/v1/committee/macro/run` a second time on the same day with `force_refresh=false` returns the existing run with `reused_today_run=true` and executes `0` LLM calls; setting `force_refresh=true` executes a new live run.
6. **Telemetry Persistence**: Every new live run persists non-zero `prompt_tokens`, `output_tokens`, and `total_tokens` in PostgreSQL (`agent_committee_runs` and `agent_analyst_outputs`) and returns them in API responses.

### UI/UX Goals
1. **White Paper Consistency**: The `Force Refresh` control, reuse notice, and token usage badge adhere to the `#FFFFFF` / `#F8FAFC` / `#E2E8F0` paper palette and `Aptos` / monospace typography tokens.
2. **Non-Intrusive Display**: Token usage badges fit cleanly in existing run header bars on both full-width and split-view layouts without wrapping awkwardly or crowding primary controls.
3. **Graceful Legacy Handling**: Older runs with `null` token usage render identically to before with no `0` or `NaN` artifacts.

---

## 6. High-Level UAT Checklist

- **UAT-1**: Run Stock Committee on a symbol with no run today -> verifies 3 Fast-tier calls (`technical`, `risk`, `executive_summary`), 2 Deep-tier calls (`fundamental`, `macro`), headline-only executive summary prompt, persisted `token_usage`, and visible token badge in UI.
- **UAT-2**: Re-click Run on the same symbol today without `Force Refresh` -> returns today's run (`reused_today_run=true`), makes 0 LLM calls, shows reuse notice.
- **UAT-3**: Enable `Force Refresh` and re-run -> executes a fresh live run and updates the active run & token badge.
- **UAT-4**: Edit `AI_FAST_MODEL` in `Admin -> RefDataEditor` -> next Stock Committee run uses the updated model for Fast-tier roles and `audit_log` records the change.
- **UAT-5**: Run Sector Committee refresh when RSS headlines exist -> verifies `use_search_grounding=False` on `technical`, `risk`, `fundamental`, `macro`.
- **UAT-6**: Send 10 sequential turns in Floating Agent Chat -> verifies prompt includes at most `AI_CHAT_MAX_TURNS` (8) messages and omits `structured_metrics` from `displayed_context`.
