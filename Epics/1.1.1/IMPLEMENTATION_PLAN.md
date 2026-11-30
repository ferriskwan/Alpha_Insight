# Implementation Plan — Epic 1.1.1 Enhancement: Industry/Sector Split View 1-Column Reflow

**Project**: `Alpha_Insight`  
**Milestone**: Epic 1.1.1 Enhancement  
**Status**: Pending Explicit User Sign-off (`proceed`)  
**Execution Mode**: Single-Engineering Thread Mode (Default)  

---

## 1. Technical Scope

| Target File | Changes Required |
| :--- | :--- |
| `frontend/src/App.tsx` | Compute `isSplit = splitMode !== 'single'` and pass `isSplitView={isSplit}` to `<IndustrySectorView />` inside `renderSubApp`. |
| `frontend/src/components/research/IndustrySectorView.tsx` | 1. Add `isSplitView?: boolean` to `IndustrySectorViewProps`.<br>2. Add container `ResizeObserver` tracking `containerWidth`.<br>3. Add `layoutMode` state (`auto`, `1-col`, `2-col`) with toolbar toggle buttons.<br>4. Compute `isSingleColumn`: `layoutMode === '1-col' ? true : layoutMode === '2-col' ? false : (isSplitView || containerWidth < 1100)`.<br>5. Structure the layout grid into: Column 1 (`space-y-5`: Heatmap, Charts) and Column 2 (`space-y-5`: Committee, News).<br>6. When `isSingleColumn` is true, render `grid-cols-1` (Column 1 followed by Column 2). When false, render `grid-cols-1 lg:grid-cols-2`. |
| `tests/frontend/epic_1_1_1.test.tsx` | Add unit tests verifying that passing `isSplitView={true}` or toggling `1 Col` reflows the grid to `grid-cols-1` with Committee below Charts, and `isSplitView={false}` maintains 2 columns. |

---

## 2. Skill Allocation
- **`spec-orchestrator`**: PRD and scope validation against user screenshot.
- **`logic-generator`**: Linear component updates in `App.tsx` and `IndustrySectorView.tsx`.
- **`deterministic-resolver`**: Fast targeted test suite execution (`vitest`) and linting (`ruff`, `tsc`).

---

## 3. Engineering Standards
- **Component Modularity**: Preserve all sub-tab capabilities (`Multi-Index Relative %` and `Single Sector Candlestick`), historical `<Date>` stepper, and RRG formula modal.
- **Tailwind Tokens**: Adhere to existing border, padding, and text tokens (`bg-slate-50`, `border-slate-200`, `text-blue-700`).
- **No Outer Shell Wrappers**: Invoke `vitest.cmd`, `tsc.cmd`, and `uv run` directly.

---

## 4. Verification Protocol
1. **Targeted Gate**:
   - `vitest tests/frontend/epic_1_1_1.test.tsx`
   - `tsc --noEmit -p frontend/tsconfig.json`
2. **Regression Gate**:
   - All 4 test files (`transactions_dual_ledger.test.tsx`, `portfolio_overview.test.tsx`, `epic_1_1.test.tsx`, `epic_1_1_1.test.tsx`).
3. **Walkthrough Document**: Update `Epics/1.1.1/walkthrough.md`.


---

## 5. Technical Scope: Area D — Capital Grouping & Aggregation

| Target File | Changes Required |
| :--- | :--- |
| rontend/src/components/portfolio/TransactionsView.tsx | 1. Define \CapitalGroupByField = 'broker' \| 'accounttype' \| 'currency' \| 'date'\ and \ALL_CAPITAL_GROUP_FIELDS\.<br>2. Define \CapitalGroup\ and \CapitalCurrencySubtotal\ interfaces.<br>3. Introduce state: \capViewMode\ (default 'list'\), \capGroupByKeys\ (default \['broker', 'accounttype', 'currency']\), \capCollapsedGroups\ (\Record<string, boolean>\).<br>4. Implement \capitalGroups\ memoized aggregation calculating record count, deposits sum, withdrawals sum, and net amount per currency.<br>5. Implement Capital grouping toolbar: \[ Grouped \| List ]\ segmented toggle, active chips container with drag/nudge/remove, \Available:\ chips pool with add button, \Reset\ button, and \Collapse All\ toggle.<br>6. Implement Grouped Capital Table: collapsible group headers with chevron, compound labels, item counts, currency subtotals (Deposits, Withdrawals, Net), and child rows with existing Edit/Delete actions.<br>7. Preserve flat table rendering when in \list\ mode. |
| 	ests/frontend/transactions_capital_cost_crud.test.tsx | Add unit tests for Capital grouping:<br>- Verify default is list mode.<br>- Verify switching to grouped mode renders toolbar with chips: Broker, Account Type, Currency.<br>- Verify group headers render correct deposits, withdrawals, and net amount subtotals.<br>- Verify collapse and expand interactions. |

---

## 6. Execution Protocol
- **Mode**: Single-Engineering Thread Mode (Default)
- **Tracking**: Task 9 in \	asklist.md\.
- **Fast Targeted Gate**: Vitest on targeted frontend test suites, TypeScript typecheck, and Ruff check.

---

## 7. Technical Scope: Area E — Costs Grouping & Aggregation

| Target File | Changes Required |
| :--- | :--- |
| `frontend/src/components/portfolio/TransactionsView.tsx` | 1. Define `CostGroupByField = 'cost_type' | 'currency' | 'date'` and `ALL_COST_GROUP_FIELDS`.<br>2. Define `CostGroup` and `CostCurrencySubtotal` interfaces.<br>3. Introduce state: `costViewMode` (default `'list'`), `costGroupByKeys` (default `['cost_type', 'currency']`), `costCollapsedGroups` (`Record<string, boolean>`).<br>4. Implement `costGroups` memoized aggregation computing cost count and sum of amounts per currency.<br>5. Implement ascending sorting of groups following `costGroupByKeys` hierarchy and date ordering of child records.<br>6. Implement Costs grouping toolbar: `[ Grouped | List ]` segmented toggle, active chips with drag/nudge/remove, `Available:` chips pool (`[ + Date ]`), `Reset` button, and `Collapse All` toggle.<br>7. Implement Grouped Costs Table: collapsible group headers with chevron, compound labels, item counts, currency subtotals (Total Cost), and child rows.<br>8. Preserve clean flat table rendering when in `list` mode. |
| `tests/frontend/transactions_capital_cost_crud.test.tsx` | Add unit tests for Costs grouping:<br>- Verify default is list mode.<br>- Verify switching to grouped mode renders toolbar with chips: Cost Type, Currency.<br>- Verify group headers render in ascending order with correct total amount subtotals.<br>- Verify collapse and expand interactions.<br>- Verify adding Date to grouping and resetting back to default. |

---

## 8. Execution Protocol
- **Mode**: Single-Engineering Thread Mode (Default)
- **Tracking**: Task 10 in `tasklist.md`.
- **Fast Targeted Gate**: Vitest on targeted frontend test suites, TypeScript typecheck, and Ruff check.

---

## 8. Technical Scope: Area F — Dynamic Cost Type Combobox (Free Text Entry & Distinct Extraction)

| Target File | Changes Required |
| :--- | :--- |
| `frontend/src/components/portfolio/TransactionsView.tsx` | 1. Implement `distinctCostTypes` memoized array merging distinct `costs.map(c => c.cost_type)` with standard baseline options (`['Commission', 'Borrow Fee', 'Platform Fee', 'Margin Cost', 'SEC Fee', 'FINRA TAF', 'Stamp Duty', 'Exchange Fee', 'Other']`), deduplicating case-insensitively and sorting alphabetically.<br>2. Add `<datalist id="cost-types-datalist">` element rendering distinct options.<br>3. In New Cost Modal: Replace rigid `<select>` with `<input list="cost-types-datalist">` allowing free-text entry or autocomplete selection, preserving exact user-entered casing.<br>4. In Edit Cost Modal: Replace rigid `<select>` with `<input list="cost-types-datalist">` with identical combobox behavior.<br>5. Preserve group aggregation and ascending sort compatibility for any new custom cost type. |
| `tests/frontend/transactions_capital_cost_crud.test.tsx` | 1. Verify New Cost modal renders `<input list="cost-types-datalist">` with datalist suggestions including `Margin Cost`.<br>2. Verify creating a cost with custom type `Margin Cost` calls `createTransCost` with exact casing.<br>3. Verify Edit Cost modal allows editing and saving new custom cost types.<br>4. Verify custom cost types partition into dedicated group headers with currency subtotals in grouped mode. |

---

## 9. Execution Protocol
- **Mode**: Single-Engineering Thread Mode (Default)
- **Tracking**: Task 11 in `tasklist.md`.
- **Fast Targeted Gate**: `vitest tests/frontend/transactions_capital_cost_crud.test.tsx`, `tsc --noEmit -p frontend/tsconfig.json`, and `uv run ruff check .`.
