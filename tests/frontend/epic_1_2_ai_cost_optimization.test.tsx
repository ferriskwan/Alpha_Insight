import React from 'react';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import '@testing-library/jest-dom';
import { TokenUsageBadge } from '../../frontend/src/design-system';
import AnalystCommitteeView from '../../frontend/src/components/research/AnalystCommitteeView';
import apiClient from '../../frontend/src/services/apiClient';

describe('Epic 1.2: AI Cost Optimization UI Controls, Token Badge & Context Pruning', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it('TokenUsageBadge renders formatted counts and returns null for legacy/empty usage', () => {
    const { container, rerender } = render(<TokenUsageBadge tokenUsage={null} />);
    expect(container.firstChild).toBeNull();

    rerender(
      <TokenUsageBadge
        tokenUsage={{
          prompt_tokens: 1620,
          output_tokens: 790,
          thinking_tokens: 120,
          total_tokens: 2530,
        }}
      />
    );
    const badge = screen.getByTestId('token-usage-badge');
    expect(badge).toHaveTextContent('Tokens: 2,530 (in 1,620 / out 790)');
    expect(badge).toHaveAttribute('title', expect.stringContaining('Thinking: 120'));
  });

  it('AnalystCommitteeView renders Force Refresh toggle, reuse notice, TokenUsageBadge, and prunes chat context', async () => {
    vi.spyOn(apiClient, 'getWatchlistItems').mockResolvedValue([
      {
        user_id: 1,
        watchlistname: 'Core',
        symbol: 'AAPL',
        name: 'Apple Inc.',
        lastPrice: 190,
        change: 1,
        changePct: 0.5,
        dayHigh: 191,
        dayLow: 189,
        volume: 1000000,
        high52: 200,
        low52: 150,
        currency: 'USD',
      },
    ]);
    vi.spyOn(apiClient, 'getCommitteeModels').mockResolvedValue([
      { id: 'gemini-4-neon', label: 'Gemini 4 Neon', provider: 'gemini', is_default: true },
    ]);
    vi.spyOn(apiClient, 'getPositions').mockResolvedValue([]);
    vi.spyOn(apiClient, 'getCommitteeRuns').mockResolvedValue([]);
    vi.spyOn(apiClient, 'getStoredAnalystOutputs').mockResolvedValue([]);
    vi.spyOn(apiClient, 'getStockAnalystData').mockResolvedValue({
      symbol: 'AAPL',
      latestPrice: 190,
      dayChange: 1,
      dayChangePct: 0.5,
      timeframe: '1D',
      indicators: { smaPeriod: 30, emaPeriod: 100, bbPeriod: 30, rsiPeriod: 13 },
      series: [],
      trades: [],
    });

    const runSpy = vi.spyOn(apiClient, 'runCommitteeAnalysis').mockResolvedValue({
      id: 42,
      user_id: 1,
      symbol: 'AAPL',
      provider: 'gemini',
      model: 'gemini-4-neon',
      consensus_bias: 'Bullish',
      consensus_confidence: 80,
      executive_summary: 'Summary body',
      vote_breakdown: { technical: 'Bullish', fundamental: 'Bullish', macro: 'Neutral', risk: 'Bullish' },
      created_at: '2026-12-29T08:00:00Z',
      token_usage: { prompt_tokens: 1200, output_tokens: 600, thinking_tokens: 100, total_tokens: 1900 },
      reused_today_run: true,
      reused_message: "Reused today's live analysis for AAPL (Run #42).",
      outputs: [
        {
          id: 101,
          run_id: 42,
          user_id: 1,
          symbol: 'AAPL',
          analyst_role: 'executive_summary',
          directional_bias: 'Bullish',
          confidence_score: 80,
          trend_status: 'Continuation',
          summary_headline: 'Bullish consensus.',
          markdown_output: 'Summary body',
          structured_metrics: { giant_blob_should_not_be_in_chat: [1, 2, 3] },
          referenced_output_ids: [],
          created_at: '2026-12-29T08:00:00Z',
        },
      ],
      chart_candles: [],
      chart_trades: [],
      past_outputs: [],
    });

    const onContextUpdate = vi.fn();
    render(<AnalystCommitteeView initialSymbol="AAPL" onContextUpdate={onContextUpdate} />);

    await waitFor(() => {
      expect(screen.getByTestId('run-committee-btn')).toBeInTheDocument();
    });

    // Click Run without Force Refresh
    fireEvent.click(screen.getByTestId('run-committee-btn'));

    await waitFor(() => {
      expect(runSpy).toHaveBeenCalledWith(expect.objectContaining({ symbol: 'AAPL', force_refresh: false }));
      expect(screen.getByTestId('committee-reuse-notice')).toHaveTextContent("Reused today's live analysis for AAPL");
      expect(screen.getByTestId('token-usage-badge')).toHaveTextContent('Tokens: 1,900 (in 1,200 / out 600)');
    });

    // Verify pruned context excludes structured_metrics
    const lastCtx = onContextUpdate.mock.calls[onContextUpdate.mock.calls.length - 1][0];
    expect(lastCtx.data.analystOutputs[0].structured_metrics).toBeUndefined();

    // Check Force Refresh and re-run
    fireEvent.click(screen.getByTestId('committee-force-refresh-checkbox'));
    fireEvent.click(screen.getByTestId('run-committee-btn'));

    await waitFor(() => {
      expect(runSpy).toHaveBeenLastCalledWith(expect.objectContaining({ symbol: 'AAPL', force_refresh: true }));
    });
  });
});
