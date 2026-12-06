import React from 'react';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor, within } from '@testing-library/react';
import '@testing-library/jest-dom';
import PortfolioOverview from '../../frontend/src/components/portfolio/PortfolioOverview';
import IndustrySectorView from '../../frontend/src/components/research/IndustrySectorView';
import { GicsSectorTreemap } from '../../frontend/src/components/research/GicsSectorTreemap';
import apiClient from '../../frontend/src/services/apiClient';

describe('Epic 1.1.2: Portfolio Overview Chart 3 Label & Chart 4 GICS Sector Heatmap', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it('labels Chart 3, removes Daily PnL & Drawdown, renders GICS Heatmap sorted by Return, and toggles horizons', async () => {
    vi.spyOn(apiClient, 'getPortfolioOverview').mockResolvedValue({
      parameters: { currency: 'SGD', selectedDate: '2026-12-04', timeframe: '6M' },
      kpis: {
        netAssetValue: 852535.84,
        cashBalance: 0,
        marginLoan: 415029.75,
        dayPnL: 0,
        realizedPnL: 32880.69,
        realizedPnLPct: 9.74,
        unrealizedPnL: -114349.9,
        unrealizedPnLPct: -33.87,
        totalPnL: -91589.0,
        totalPnLPct: -27.13,
        capital: 337599.5,
        capitalPct: 39.6,
        margin: 415029.75,
        marginPct: 122.94,
        totalPortfolio: 482055.65,
        totalPortfolioPct: 42.79,
        pctReturn: -27.13,
        currency: 'SGD',
      },
      chart1_portfolio_capital_margin: [
        {
          date: '2026-12-03',
          portfolioSize: 470000,
          portfolioSizePct: 0,
          capital: 337599.5,
          capitalPct: 0,
          margin: 415029.75,
          marginPct: 0,
        },
        {
          date: '2026-12-04',
          portfolioSize: 482055.65,
          portfolioSizePct: 2.57,
          capital: 337599.5,
          capitalPct: 0,
          margin: 415029.75,
          marginPct: 0,
        },
      ],
      chart2_pnl_breakdown: {
        portfolio: [{ date: '2026-12-04', pnl: -91589, pnlPct: -27.13 }],
        stocks: {},
      },
      chart3_asset_allocation: [
        {
          category: 'Equities',
          symbol: 'GLW',
          name: 'GLW',
          quantity: 1000,
          price: 186,
          value: 186000,
          percentage: 38.5,
          currency: 'SGD',
        },
      ],
      chart4_daily_pnl_drawdown: [],
      trade_annotations: [],
      capital_annotations: [],
    });

    vi.spyOn(apiClient, 'getPortfolioCommentary').mockResolvedValue({
      cached: true,
      lastUpdated: '2026-12-04T10:00:00Z',
      commentaries: {
        technical: { title: 'Technical Posture', status: 'Bearish', content: 'Support watch.' },
        fundamental: { title: 'Fundamental Analysis', status: 'Cautious', content: 'Capital steady.' },
        macro: { title: 'Macroeconomic Context', status: 'Caution', content: 'Rates stable.' },
        risk: { title: 'Risk Management', status: 'Elevated', content: 'Margin monitored.' },
      },
      fallback_warning: null,
    });

    const sectorSpy = vi.spyOn(apiClient, 'getSectorPerformance').mockImplementation(async (horizon = '1D') => ({
      horizon,
      asOfDate: '2026-12-04',
      benchmark: 'SPY',
      benchmarkReturn: horizon === '1W' ? 1.45 : 0.04,
      sectors: [
        { id: 'XLC', ticker: 'XLC', label: 'Communication Services', value: -1.75, weight: 9.1, subtext: 'XLC', relativeRotation: 'Weakening', rsScore: 0.98, rsMomentum: -0.02 },
        { id: 'XLK', ticker: 'XLK', label: 'Information Technology', value: horizon === '1W' ? 3.2 : 1.84, weight: 29.5, subtext: 'XLK', relativeRotation: 'Improving', rsScore: 0.9661, rsMomentum: 0.04 },
        { id: 'XLB', ticker: 'XLB', label: 'Materials', value: 1.24, weight: 2.4, subtext: 'XLB', relativeRotation: 'Weakening', rsScore: 0.99, rsMomentum: -0.01 },
      ],
    }));

    render(<PortfolioOverview />);

    // Chart 3 retains full name with Chart 3 prefix
    expect(await screen.findByText('Chart 3: Asset & Currency Exposure Distribution')).toBeInTheDocument();

    // Daily PnL & High-Water Mark Drawdown is deleted
    expect(screen.queryByText(/Daily PnL & High-Water Mark Drawdown/i)).not.toBeInTheDocument();

    // Chart 4 is GICS Sector Performance Heatmap defaulting to 1D
    expect(screen.getByText('Chart 4: GICS Sector Performance Heatmap')).toBeInTheDocument();
    expect(sectorSpy).toHaveBeenCalledWith('1D');

    // Treemap container and tiles enforce boundary containment (overflow-hidden + min-w-0)
    const treemap = screen.getByTestId('gics-sector-treemap');
    expect(treemap).toHaveClass('w-full', 'overflow-hidden');

    // Treemap tiles sorted by Return descending (XLK +1.84% before XLB +1.24% before XLC -1.75%)
    const tiles = await screen.findAllByTestId(/^sector-tile-/);
    expect(tiles[0]).toHaveAttribute('data-testid', 'sector-tile-XLK');
    expect(tiles[0]).toHaveClass('min-w-0', 'overflow-hidden');
    expect(tiles[1]).toHaveAttribute('data-testid', 'sector-tile-XLB');
    expect(tiles[0]).toHaveAttribute('title', expect.stringContaining('XLK — Information Technology'));

    // Chart 3 holdings legend uses active currency prefix (S$ for SGD, not hardcoded $)
    expect(screen.getByText('S$186k')).toBeInTheDocument();

    // Toggle to 1W horizon
    const btn1W = screen.getByRole('button', { name: '1W' });
    fireEvent.click(btn1W);

    await waitFor(() => {
      expect(sectorSpy).toHaveBeenCalledWith('1W');
    });
    expect(await screen.findByText(/\+3\.20%/)).toBeInTheDocument();
  });

  it('clears stale overview fallback_warning banner immediately when AI Analysis succeeds live', async () => {
    vi.spyOn(apiClient, 'getPortfolioOverview').mockResolvedValue({
      parameters: { currency: 'SGD', selectedDate: '2026-12-06', timeframe: '6M' },
      kpis: {
        netAssetValue: 268751,
        cashBalance: 0,
        marginLoan: 413257,
        dayPnL: 0,
        realizedPnL: 10830,
        realizedPnLPct: 5.48,
        unrealizedPnL: -92062,
        unrealizedPnLPct: -46.61,
        totalPnL: -88917,
        totalPnLPct: -45.02,
        capital: 197512,
        capitalPct: 41.4,
        margin: 413257,
        marginPct: 209.23,
        totalPortfolio: 268751,
        totalPortfolioPct: 36.07,
        pctReturn: -45.02,
        currency: 'SGD',
      },
      chart1_portfolio_capital_margin: [],
      chart2_pnl_breakdown: { portfolio: [], stocks: {} },
      chart3_asset_allocation: [],
      chart4_daily_pnl_drawdown: [],
      trade_annotations: [],
      capital_annotations: [],
      fallback_warning: 'Google Gemini credits depleted (402 RESOURCE_EXHAUSTED). Operating in deterministic fallback mode.',
    });

    vi.spyOn(apiClient, 'getPortfolioCommentary').mockResolvedValue({
      cached: true,
      lastUpdated: '2026-11-26T10:00:00Z',
      commentaries: {
        technical: { title: 'Technical Posture', status: 'Bearish', content: 'Old fallback.' },
        fundamental: { title: 'Fundamental Analysis', status: 'Cautious', content: 'Old fallback.' },
        macro: { title: 'Macroeconomic Context', status: 'Caution', content: 'Old fallback.' },
        risk: { title: 'Risk Management', status: 'Elevated', content: 'Old fallback.' },
      },
      fallback_warning: 'Google Gemini credits depleted (402 RESOURCE_EXHAUSTED). Operating in deterministic fallback mode.',
    });

    vi.spyOn(apiClient, 'getSectorPerformance').mockResolvedValue({
      horizon: '1D',
      asOfDate: '2026-12-06',
      benchmark: 'SPY',
      benchmarkReturn: 0.0,
      sectors: [],
    });

    vi.spyOn(apiClient, 'refreshPortfolioCommentary').mockResolvedValue({
      cached: false,
      lastUpdated: '2026-12-06T12:55:00Z',
      commentaries: {
        technical: { title: 'Technical Posture', status: 'Bullish', content: '- Live Gemini commentary.' },
        fundamental: { title: 'Fundamental Analysis', status: 'Favorable', content: '- Live Gemini commentary.' },
        macro: { title: 'Macroeconomic Context', status: 'Stable', content: '- Live Gemini commentary.' },
        risk: { title: 'Risk Management', status: 'Moderate', content: '- Live Gemini commentary.' },
      },
      fallback_warning: null,
    });

    render(<PortfolioOverview />);

    expect(await screen.findByText(/AI Provider Service Notice:/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /AI Analysis/i }));

    await waitFor(() => {
      expect(screen.queryByText(/AI Provider Service Notice:/i)).not.toBeInTheDocument();
    });
    expect(screen.getAllByText(/Live Gemini commentary/i).length).toBeGreaterThan(0);
  });
});

describe('Epic 1.1.2: By Industry / Sector Option C, Vote Counts, Markdown & News Pagination', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.spyOn(apiClient, 'getCommitteeModels').mockResolvedValue([
      { id: 'gemini-4-neon', label: 'Gemini 4 Neon', provider: 'gemini', is_default: true },
      { id: 'gemini-4-argon', label: 'Gemini 4 Argon', provider: 'gemini', is_default: false },
      { id: 'kimi-k2-0711-preview', label: 'Moonshot Kimi K2', provider: 'kimi', is_default: false },
    ]);
    vi.spyOn(apiClient, 'getSectorPerformance').mockResolvedValue({
      horizon: '1D',
      asOfDate: '2026-12-04',
      benchmark: 'SPY',
      benchmarkReturn: 0.04,
      sectors: [
        { id: 'XLK', ticker: 'XLK', label: 'Information Technology', value: 1.84, weight: 29.5, subtext: 'XLK', relativeRotation: 'Improving', rsScore: 0.9661, rsMomentum: 0.04 },
        { id: 'XLF', ticker: 'XLF', label: 'Financials', value: -1.07, weight: 13.2, subtext: 'XLF', relativeRotation: 'Weakening', rsScore: 1.01, rsMomentum: -0.01 },
      ],
    });
  });

  it('shows Quantitative Baseline badge with no amber alert, allows adhoc model selection, renders Markdown, tallies votes, and paginates news', async () => {
    const newsList = Array.from({ length: 12 }, (_, idx) => ({
      title: `Tech Headline #${idx + 1}`,
      url: `https://finance.yahoo.com/news/${idx + 1}`,
      publisher: 'Yahoo Finance',
      published_at: 'Fri, 04 Dec 2026',
    }));

    vi.spyOn(apiClient, 'getSectorCommittee').mockResolvedValue({
      run_id: 104,
      symbol: 'XLK',
      sector_name: 'Information Technology',
      provider: 'deterministic',
      model: 'quantitative-baseline',
      consensus_bias: 'Bearish',
      consensus_confidence: 80,
      executive_summary: '### Consolidated Committee Synthesis\n- **Technical**: 1M `-5.34%` posture.',
      vote_breakdown: { technical: 'Bearish', fundamental: 'Bearish', macro: 'Neutral', risk: 'Bearish' },
      outputs: [],
      news_sources: newsList,
      daily_quota_reached: false,
      fallback_warning: null,
      created_at: new Date().toISOString(),
    });

    const refreshSpy = vi.spyOn(apiClient, 'refreshSectorCommittee').mockResolvedValue({
      run_id: 105,
      symbol: 'XLK',
      sector_name: 'Information Technology',
      provider: 'gemini',
      model: 'gemini-4-argon',
      consensus_bias: 'Bullish',
      consensus_confidence: 86,
      executive_summary: '### Live AI Synthesis\n- **Bullish** breakout confirmed.',
      vote_breakdown: { bullish: 3, neutral: 1, bearish: 0 },
      outputs: [],
      news_sources: newsList,
      daily_quota_reached: true,
      fallback_warning: null,
      created_at: new Date().toISOString(),
    });

    render(<IndustrySectorView />);

    // 1. Quiet neutral Quantitative Baseline badge, NO amber Provider Notice banner
    expect(await screen.findByTestId('sector-baseline-badge')).toHaveTextContent('Quantitative Baseline');
    expect(screen.queryByText(/AI Provider Service Notice:/i)).not.toBeInTheDocument();

    // 2. Vote breakdown accurately tallies role-keyed map (0 / 1 / 3, not 0 / 0 / 0)
    const votes = screen.getByTestId('sector-vote-breakdown');
    expect(votes).toHaveTextContent('Bullish: 0');
    expect(votes).toHaveTextContent('Neutral: 1');
    expect(votes).toHaveTextContent('Bearish: 3');

    // 3. Markdown rendered as real heading (not literal "### Consolidated Committee Synthesis")
    expect(screen.getByRole('heading', { name: 'Consolidated Committee Synthesis' })).toBeInTheDocument();
    expect(screen.queryByText(/### Consolidated Committee Synthesis/)).not.toBeInTheDocument();

    // 4. Cited Sector News & Feed paginates 5 per page (Page 1 of 3 • 12 articles)
    expect(screen.getByTestId('sector-news-pagination')).toHaveTextContent('Page 1 of 3 • 12 articles');
    expect(screen.getByText('Tech Headline #1')).toBeInTheDocument();
    expect(screen.getByText('Tech Headline #5')).toBeInTheDocument();
    expect(screen.queryByText('Tech Headline #6')).not.toBeInTheDocument();

    const newsPager = screen.getByTestId('sector-news-pagination');
    fireEvent.click(within(newsPager).getByRole('button', { name: /Next/i }));
    expect(newsPager).toHaveTextContent('Page 2 of 3 • 12 articles');
    expect(screen.getByText('Tech Headline #6')).toBeInTheDocument();
    expect(screen.queryByText('Tech Headline #1')).not.toBeInTheDocument();

    fireEvent.click(within(newsPager).getByRole('button', { name: /Prev/i }));
    expect(newsPager).toHaveTextContent('Page 1 of 3 • 12 articles');

    // 5. Select model from dropdown & click discretionary AI Analysis (not locked by baseline!)
    const modelSelect = screen.getByRole('combobox', { name: /Agent Model/i });
    fireEvent.change(modelSelect, { target: { value: 'gemini-4-argon' } });

    const aiBtn = screen.getByRole('button', { name: /AI Analysis/i });
    fireEvent.click(aiBtn);

    await waitFor(() => {
      expect(refreshSpy).toHaveBeenCalledWith('XLK', 'gemini', 'gemini-4-argon');
    });

    // After live AI run succeeds today, XLK button switches to Analyzed Today (1/day)
    expect(await screen.findByText('Analyzed Today (1/day)')).toBeInTheDocument();
  });

  it('prevents small-weight tiles from being crushed by XLK in Quadrants sort mode', () => {
    const sectors = [
      { id: 'XLF', ticker: 'XLF', label: 'Financials', value: 0.16, weight: 13.2, subtext: 'XLF', relativeRotation: 'Leading', rsScore: 1.02, rsMomentum: 0.01 },
      { id: 'XLV', ticker: 'XLV', label: 'Healthcare', value: 1.39, weight: 12.4, subtext: 'XLV', relativeRotation: 'Leading', rsScore: 1.03, rsMomentum: 0.01 },
      { id: 'XLY', ticker: 'XLY', label: 'Consumer Discretionary', value: -1.43, weight: 10.3, subtext: 'XLY', relativeRotation: 'Leading', rsScore: 1.01, rsMomentum: 0.01 },
      { id: 'XLC', ticker: 'XLC', label: 'Communication Services', value: -0.19, weight: 9.1, subtext: 'XLC', relativeRotation: 'Leading', rsScore: 1.01, rsMomentum: 0.01 },
      { id: 'XLI', ticker: 'XLI', label: 'Industrials', value: -1.04, weight: 8.7, subtext: 'XLI', relativeRotation: 'Leading', rsScore: 1.01, rsMomentum: 0.01 },
      { id: 'XLP', ticker: 'XLP', label: 'Consumer Staples', value: 1.23, weight: 5.9, subtext: 'XLP', relativeRotation: 'Leading', rsScore: 1.02, rsMomentum: 0.01 },
      { id: 'XLB', ticker: 'XLB', label: 'Materials', value: 1.49, weight: 2.4, subtext: 'XLB', relativeRotation: 'Leading', rsScore: 1.02, rsMomentum: 0.01 },
      { id: 'XLU', ticker: 'XLU', label: 'Utilities', value: 0.14, weight: 2.3, subtext: 'XLU', relativeRotation: 'Leading', rsScore: 1.01, rsMomentum: 0.01 },
      { id: 'XLRE', ticker: 'XLRE', label: 'Real Estate', value: 0.55, weight: 2.2, subtext: 'XLRE', relativeRotation: 'Leading', rsScore: 1.01, rsMomentum: 0.01 },
      { id: 'XLE', ticker: 'XLE', label: 'Energy', value: -0.64, weight: 3.8, subtext: 'XLE', relativeRotation: 'Improving', rsScore: 0.99, rsMomentum: 0.01 },
      { id: 'XLK', ticker: 'XLK', label: 'Information Technology', value: -4.98, weight: 29.5, subtext: 'XLK', relativeRotation: 'Lagging', rsScore: 0.95, rsMomentum: -0.02 },
    ];

    render(<GicsSectorTreemap sectors={sectors} sortBy="quadrant" selectedTicker="XLRE" onSelectTicker={vi.fn()} />);

    for (const ticker of ['XLU', 'XLRE', 'XLE', 'XLB']) {
      const tile = screen.getByTestId(`sector-tile-${ticker}`);
      expect(Number(tile.getAttribute('data-share-pct'))).toBeGreaterThanOrEqual(17);
      expect(tile).toHaveAttribute('data-layout', 'stacked');
    }

    const xlkTile = screen.getByTestId('sector-tile-XLK');
    expect(xlkTile).toHaveAttribute('data-layout', 'wide');
    expect(Number(xlkTile.getAttribute('data-share-pct'))).toBeGreaterThan(
      Number(screen.getByTestId('sector-tile-XLRE').getAttribute('data-share-pct'))
    );
    expect(screen.getByText('+0.55%')).toBeInTheDocument();
    expect(screen.getByText('+1.49%')).toBeInTheDocument();
    expect(screen.getByText('-4.98%')).toBeInTheDocument();
  });
});
