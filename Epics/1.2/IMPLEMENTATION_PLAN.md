# Implementation Plan — Epic 1.2: AI Analysis Cost Optimization (Option B)

**Project**: `Alpha_Insight`  
**Milestone**: Epic 1.2  
**PRD Reference**: [Epics/1.2/PRD.md](file:///c:/Users/ferri/devt/Alpha_Insight/Epics/1.2/PRD.md)  
**Scope Classification**: `[SCOPE: MAJOR_ARCHITECTURAL]`  
**Status**: Approved — Executing in Single-Engineering Thread Mode

---

## 1. Technical Scope

### 1.1 Database & Alembic Migration
- **New Migration**: `alembic/versions/0012_ai_token_telemetry_and_cost_sysvalues.py` (`revision = "0012"`, `down_revision = "0011"`).
  - Add nullable integer columns to `agent_committee_runs`: `prompt_tokens`, `output_tokens`, `thinking_tokens`, `total_tokens`.
  - Add nullable columns to `agent_analyst_outputs`: `prompt_tokens` (`INTEGER`), `output_tokens` (`INTEGER`), `thinking_tokens` (`INTEGER`), `total_tokens` (`INTEGER`), `model_used` (`VARCHAR(64)`).
  - Idempotently seed 10 `AI_*` rows in `sysvalue` (checking existing keys first so SQLite test DBs and PostgreSQL both succeed cleanly):
    - `AI_FAST_MODEL` (`STRING`, `gemini-4-hydrogen`)
    - `AI_DEEP_MODEL` (`STRING`, `gemini-4-neon`)
    - `AI_MAX_OUTPUT_TOKENS_SPECIALIST` (`NUMBER`, `1500`)
    - `AI_MAX_OUTPUT_TOKENS_SUMMARY` (`NUMBER`, `900`)
    - `AI_MAX_OUTPUT_TOKENS_CHAT` (`NUMBER`, `1000`)
    - `AI_THINKING_BUDGET_FAST` (`NUMBER`, `256`)
    - `AI_THINKING_BUDGET_DEEP` (`NUMBER`, `1024`)
    - `AI_MACRO_CACHE_TTL_HOURS` (`NUMBER`, `24`)
    - `AI_CHAT_MAX_TURNS` (`NUMBER`, `8`)
    - `AI_DAILY_REUSE_ENABLED` (`STRING`, `true`)
  - Implement clean `downgrade()` dropping added columns and seeded `AI_*` rows.
- **ORM Models** (`backend/db/models.py`):
  - Add the new mapped columns to `AgentCommitteeRun` and `AgentAnalystOutput`.

### 1.2 Backend Configuration & Runtime Resolver
- **`backend/config.py`**:
  - Add typed fallback defaults on `Settings`:
    - `gemini_fast_model: str = Field(default="gemini-4-hydrogen", alias="GEMINI_FAST_MODEL")`
    - `ai_max_output_tokens_specialist: int = Field(default=1500, alias="AI_MAX_OUTPUT_TOKENS_SPECIALIST")`
    - `ai_max_output_tokens_summary: int = Field(default=900, alias="AI_MAX_OUTPUT_TOKENS_SUMMARY")`
    - `ai_max_output_tokens_chat: int = Field(default=1000, alias="AI_MAX_OUTPUT_TOKENS_CHAT")`
    - `ai_thinking_budget_fast: int = Field(default=256, alias="AI_THINKING_BUDGET_FAST")`
    - `ai_thinking_budget_deep: int = Field(default=1024, alias="AI_THINKING_BUDGET_DEEP")`
    - `ai_macro_cache_ttl_hours: int = Field(default=24, alias="AI_MACRO_CACHE_TTL_HOURS")`
    - `ai_chat_max_turns: int = Field(default=8, alias="AI_CHAT_MAX_TURNS")`
    - `ai_daily_reuse_enabled: bool = Field(default=True, alias="AI_DAILY_REUSE_ENABLED")`
- **`backend/repositories/sys_repo.py`**:
  - Add `AIRuntimeConfig` dataclass and `get_ai_runtime_config(db: Optional[Session]) -> AIRuntimeConfig` helper that queries `public.sysvalue` for `AI_*` keys and falls back to `get_settings()` defaults when `db is None` or a key is missing.

### 1.3 Backend Schemas
- **`backend/schemas/committee.py`**:
  - Add `TokenUsageDTO` (`prompt_tokens: int`, `output_tokens: int`, `thinking_tokens: int = 0`, `total_tokens: int`).
  - Add `force_refresh: bool = False` to `CommitteeRunRequest` and `MacroAnalysisRunRequest`.
  - Add optional `model_used: Optional[str] = None` and `token_usage: Optional[TokenUsageDTO] = None` to `AgentAnalystOutputResponse`.
  - Add optional `token_usage: Optional[TokenUsageDTO] = None`, `reused_today_run: bool = False`, and `reused_message: Optional[str] = None` to `CommitteeRunSummaryResponse` (inherited by `CommitteeRunDetailResponse`).
  - Add optional `token_usage: Optional[TokenUsageDTO] = None` to `AgentContextualChatResponse`.
  - Add optional `reused_today_run: bool = False` and `reused_message: Optional[str] = None` to `MacroWorkbenchResponse`.

### 1.4 Backend Prompt Builders & Payload Compaction
- **`backend/services/prompt_builder.py`**:
  - Replace all `json.dumps(..., indent=2, default=str)` calls with a shared `_compact_json(obj)` helper (`json.dumps(obj, separators=(",", ":"), default=str)`).
  - Add explicit conciseness constraints (2–3 bullets per section, ~250–350 words for specialists; 1 sentence per analyst + up to 3 bullets / ~150–200 words for `executive_summary`).
  - Update `build_macro_strategist_prompt` with an optional `use_cached_macro_only: bool = False` flag that instructs the analyst to synthesize from injected `latest_stored_macro_outputs` + DB macro/FX/sector data when a fresh `MACRO` run exists.
  - Update `build_contextual_chat_prompt` to accept `max_turns: int = 8` and slice `messages[-max_turns:]`.
- **`backend/repositories/committee_repo.py`**:
  - Remove `"recent_candles": series[-10:]` from `technical_context` in `build_domain_contexts_for_symbol`.
  - Generalize `find_today_live_sector_run` into `find_today_live_run(db: Session, symbol: str) -> Optional[AgentCommitteeRun]` (keep `find_today_live_sector_run` as a thin wrapper for backward compatibility).
  - Add `has_fresh_live_macro_run(db: Session, ttl_hours: int) -> bool` checking whether the latest non-baseline, non-fallback `MACRO` run is within `ttl_hours`.
  - Update `create_committee_run_with_outputs` and `serialize_analyst_output` to persist and return `prompt_tokens`, `output_tokens`, `thinking_tokens`, `total_tokens`, and `model_used`.
  - Update `get_latest_sector_committee_payload` to include `token_usage` on the response payload.

### 1.5 Backend AI Orchestration & API Endpoints
- **`backend/services/agent_orchestrator.py`**:
  - Update `_call_gemini_sync` to accept `max_output_tokens: Optional[int] = None` and `thinking_budget: Optional[int] = None`:
    - Build `types.GenerateContentConfig` with `max_output_tokens`, optional `tools=[GoogleSearch()]`, and `thinking_config=types.ThinkingConfig(thinking_budget=thinking_budget)` (with safe retry without `thinking_config` if a model rejects thinking config).
    - Check `candidate.finish_reason` and log a warning on `MAX_TOKENS`.
  - Add `_extract_gemini_token_usage(response)` and `_extract_kimi_token_usage(completion)` helpers returning `{prompt_tokens, output_tokens, thinking_tokens, total_tokens}`.
  - Add `_resolve_role_model(role_tag, provider, requested_model, ai_cfg)` implementing the 2-tier split:
    - `kimi` provider -> all roles use `requested_model or settings.kimi_default_model`.
    - `gemini` provider -> Deep roles (`fundamental`, `macro`, `macro_us`, `macro_apac`, `macro_secular`) use `requested_model or ai_cfg.deep_model`; Fast roles (`technical`, `risk`, `executive_summary`, `portfolio_commentary`, `chat`) use `ai_cfg.fast_model`.
  - Update `_invoke_llm_text` to accept `max_output_tokens`, `thinking_budget`, and record `token_usage` + `model_used` into `domain_metrics` (or return a structured tuple).
  - Update `run_committee_orchestration`:
    - Accept `ai_config: Optional[AIRuntimeConfig] = None` and `use_fresh_macro_cache: bool = False`.
    - Role-filter `past_outputs` per specialist (`[p for p in past_outputs if p.get("analyst_role") == role][:lookback_runs]`) and for `executive_summary`.
    - Set `use_search_grounding = not use_fresh_macro_cache` for `macro`.
    - Pass only `directional_bias`, `confidence_score`, `trend_status`, and `summary_headline` (omitting `markdown_output`) into `build_executive_summary_prompt`.
    - Aggregate `token_usage` totals across all 5 calls into the orchestration result.
  - Update `run_sector_committee_orchestration`:
    - Use Fast tier for `technical`, `risk`, `executive_summary`; Deep tier for `fundamental`, `macro`.
    - Set `use_search_grounding=False` for `technical` and `risk`; set `use_search_grounding = (len(news_items) == 0)` for `fundamental` and `macro`.
    - Aggregate `token_usage` totals.
  - Update `run_macro_workbench_orchestration`:
    - Pass `ai_config` ceilings and Deep-tier thinking budget; aggregate `token_usage` totals.
  - Update `run_contextual_agent_chat`:
    - Use Fast tier (`ai_cfg.fast_model`) when provider is `gemini`, pass `max_output_tokens=ai_cfg.max_output_tokens_chat`, `thinking_budget=ai_cfg.thinking_budget_fast`, and `max_turns=ai_cfg.chat_max_turns`; return `token_usage`.
  - Update `_synthesize_portfolio_commentary_with_gemini`:
    - Use Fast tier (`ai_cfg.fast_model`), `max_output_tokens=ai_cfg.max_output_tokens_summary`, `thinking_budget=ai_cfg.thinking_budget_fast`; persist `token_usage` on the `PORTFOLIO` `AgentCommitteeRun` row.
  - Update `_run_gemini_analysis` (`/api/analyze`):
    - Compute `use_search_grounding` from `request.modules` (`newsScan`, `secularIndustry`, `fundamental`); apply specialist `max_output_tokens`.
- **`backend/api/v1/committee.py`**:
  - `POST /api/v1/committee/run`: Load `ai_cfg = get_ai_runtime_config(db)`. If `ai_cfg.daily_reuse_enabled` and `not payload.force_refresh`, check `find_today_live_run(db, clean_symbol)` and return the persisted run with `reused_today_run=True` and `reused_message`. Otherwise check `has_fresh_live_macro_run(db, ai_cfg.macro_cache_ttl_hours)` and pass `ai_cfg` into `run_committee_orchestration`.
  - `POST /api/v1/committee/macro/run`: Same `daily_reuse_enabled` + `force_refresh` check against `find_today_live_run(db, "MACRO")`.
  - `POST /api/v1/committee/chat`: Load `ai_cfg = get_ai_runtime_config(db)` and pass to `run_contextual_agent_chat`.
  - Include `token_usage` in `GET /runs`, `GET /runs/{run_id}`, `GET /macro/latest`, `POST /macro/run`, and `POST /run`.
- **`backend/api/v1/research.py`**:
  - `POST /api/v1/research/sectors/{symbol}/committee/refresh`: Load `ai_cfg = get_ai_runtime_config(db)` and pass into `run_sector_committee_orchestration`.

### 1.6 Frontend Types, Context Pruning & UI Controls
- **`frontend/src/types/api.ts`**:
  - Add `TokenUsageDTO`, optional `force_refresh?: boolean` on `CommitteeRunRequestPayload`, and optional `token_usage`, `reused_today_run`, `reused_message`, `model_used` on run/output/chat/sector DTOs.
- **`frontend/src/services/apiClient.ts`**:
  - Add optional `force_refresh?: boolean` parameter to `runMacroWorkbenchAnalysis`.
- **Shared Reusable Token Badge (`frontend/src/design-system/components/TokenUsageBadge.tsx` + export in `design-system/index.ts`)**:
  - Single DRY component adhering to White Paper tokens (`bg-slate-50 border border-slate-200 text-slate-600 font-mono text-[11px] px-2 py-0.5 rounded`).
  - Renders `Tokens: 2,410 (in 1,620 / out 790)` with native `title` tooltip including thinking tokens when `thinking_tokens > 0`. Returns `null` when `tokenUsage` is missing or `total_tokens <= 0`.
- **`frontend/src/components/research/AnalystCommitteeView.tsx`**:
  - Add compact `Force Refresh` checkbox next to the Run button (unchecked by default), passing `force_refresh` to `apiClient.runCommitteeAnalysis`.
  - Display subtle reuse notice when `activeRun?.reused_today_run` is true.
  - Render `<TokenUsageBadge tokenUsage={activeRun?.token_usage} />` in the active run header.
  - Prune `onContextUpdate` payload: strip `structured_metrics` from `analystOutputs`, keeping only `analyst_role`, `directional_bias`, `confidence_score`, `trend_status`, `summary_headline`, and the active tab's `markdown_output`.
- **`frontend/src/components/research/MacroeconomicsView.tsx`**:
  - Add compact `Force Refresh` checkbox next to the Run button, reuse notice, and `<TokenUsageBadge tokenUsage={activeRun?.token_usage} />`.
  - Prune `onContextUpdate` payload to omit `structured_metrics` from `analystOutputs`.
- **`frontend/src/components/research/IndustrySectorView.tsx`**:
  - Render `<TokenUsageBadge tokenUsage={committeeData?.token_usage} />` in the sector committee run header.
  - Prune `onContextUpdate` payload from full `res` down to `{ symbol, sector_name, consensus_bias, consensus_confidence, executive_summary, vote_breakdown, outputs: compactOutputs }`.

### 1.7 CI/CD Branch Promotion Guard
- **`.github/workflows/ci-gate.yml`**:
  - Add `branch-promotion-guard` (`Tier 0: Branch Promotion Policy`) job triggered on `pull_request`.
  - Reject any PR where `github.base_ref == "main"` and `github.head_ref != "dev"`.
  - Reject any PR where `github.base_ref == "dev"` and `github.head_ref == "main"`.
- **`tests/backend/test_epic_1_2_ai_cost_optimization.py`**:
  - Add unit test verifying `.github/workflows/ci-gate.yml` defines `branch-promotion-guard` enforcing `dev -> main` only.

---

## 2. Skill Allocation

| Phase / Stream | Skill(s) | Responsibility |
| :--- | :--- | :--- |
| Specification & Final Audit | `spec-orchestrator` | Verify PRD alignment, no hardcoding, DRY compliance, and Full CI-Parity Gate |
| Implementation (Single-Thread) | `logic-generator` | Execute DB migration, backend services/endpoints, frontend components, and unit tests |
| Implementation (Swarm Mode, if selected) | `swarm-dispatcher`, `backend-worker`, `frontend-worker`, `test-worker`, `swarm-integrator` | Phase 1 schema/contract baseline -> Phase 2 parallel BE/FE/QA streams -> convergence |
| Verification Gate | `deterministic-resolver` | Run Fast Targeted Gate during inner loop; Full 3-Tier CI-Parity Gate (`ruff`, `mypy`, `pytest`, `vitest`) before completion |

---

## 3. Engineering & Testing Standards

- **Zero Magic Numbers**: All token ceilings, thinking budgets, model IDs, TTLs, and chat turn limits resolve from `public.sysvalue` with `backend/config.py` defaults.
- **DRY**: Use a single `TokenUsageBadge` component across Stock, Macro, and Sector views; use a single `find_today_live_run` repository helper and `_compact_json` helper on the backend.
- **Unit & Integration Test Coverage**:
  - `tests/backend/test_epic_1_2_ai_cost_optimization.py`:
    - `get_ai_runtime_config` reads `sysvalue` overrides and falls back to `config.py`.
    - 2-tier model routing (`gemini-4-hydrogen` for Fast roles, `gemini-4-neon` / user model for Deep roles, Kimi override).
    - Selective search grounding (Sector `technical`/`risk` = `False`; Sector `fundamental`/`macro` = `False` when RSS present; Stock `macro` = `False` when fresh `MACRO` run exists; `/api/analyze` respects modules).
    - Compact JSON serialization, role-filtered `past_outputs`, `recent_candles` omitted, headline-only `executive_summary` prompt, chat turn window truncation.
    - Daily reuse guard (`force_refresh=False` returns cached run with 0 LLM calls; `force_refresh=True` runs live).
    - Token usage extraction (`usage_metadata`), persistence on `AgentCommitteeRun` & `AgentAnalystOutput`, and `MAX_TOKENS` warning log.
  - `tests/frontend/epic_1_2_ai_cost_optimization.test.tsx`:
    - `TokenUsageBadge` rendering and null-safety for legacy runs.
    - `Force Refresh` checkbox state and reuse notice in `AnalystCommitteeView` and `MacroeconomicsView`.
    - Pruned `onContextUpdate` payload verification (no `structured_metrics` leaked into chat context).
- **Command Execution Standard**: All Python commands run via `uv run` (`uv run pytest`, `uv run ruff check .`, `uv run mypy backend`), frontend tests via `npx vitest run`.

---

## 4. Verification Plan

1. **Migration Check**: Apply migration `0012` against local/test DB cleanly and verify `upgrade` + `downgrade` + idempotency.
2. **Fast Targeted Gate (Inner Loop)**:
   - `uv run ruff check <changed_files>`
   - `uv run pytest tests/backend/test_epic_1_2_ai_cost_optimization.py`
   - `npx vitest run tests/frontend/epic_1_2_ai_cost_optimization.test.tsx`
3. **Full CI-Parity Gate (Pre-Handoff)**:
   - Tier 1: `uv run ruff check .` & `uv run ruff format --check .`
   - Tier 2: `uv run mypy backend`
   - Tier 3: `uv run pytest -n auto` & `npx vitest run`
