import './setup';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import React from 'react';
import TransactionsView from '../../frontend/src/components/portfolio/TransactionsView';
import apiClient from '../../frontend/src/services/apiClient';

describe('TransactionsView Capital & Costs CRUD Actions', () => {
  const mockCapital = [
    {
      id: 101,
      user_id: 1,
      broker: 'Saxo',
      transtype: 'D',
      accounttype: 'M',
      amount: 30000.0,
      currency: 'SGD',
      date: '2026-07-07T00:00:00',
      remarks: 'Capital injection to pare down cost',
    },
    {
      id: 102,
      user_id: 1,
      broker: 'Kim Eng',
      transtype: 'W',
      accounttype: 'C',
      amount: -15000.0,
      currency: 'USD',
      date: '2026-07-03T00:00:00',
      remarks: 'Withdrawal for rebalancing',
    },
    {
      id: 103,
      user_id: 1,
      broker: 'Saxo',
      transtype: 'F',
      accounttype: 'M',
      amount: 15391.02,
      currency: 'USD',
      date: '2026-07-01T00:00:00',
      remarks: 'FX SGD->USD',
    },
    {
      id: 104,
      user_id: 1,
      broker: 'Saxo',
      transtype: 'F',
      accounttype: 'M',
      amount: -20000.0,
      currency: 'SGD',
      date: '2026-07-01T00:00:00',
      remarks: 'FX SGD->USD',
    },
  ];

  const mockCosts = [
    {
      id: 201,
      user_id: 1,
      trade_id: 12,
      cost_type: 'commission',
      amount: 15.5,
      currency: 'SGD',
      date: '2026-07-07T00:00:00',
      remarks: 'Broker execution fee',
    },
  ];

  beforeEach(() => {
    vi.restoreAllMocks();
    vi.spyOn(apiClient, 'getTrades').mockResolvedValue([]);
    vi.spyOn(apiClient, 'getCapital').mockResolvedValue(mockCapital as any);
    vi.spyOn(apiClient, 'getTransCosts').mockResolvedValue(mockCosts as any);
    vi.spyOn(apiClient, 'getPositions').mockResolvedValue([]);
    vi.spyOn(apiClient, 'getWatchlistItems').mockResolvedValue([]);
  });

  it('renders Capital Actions column, opens Edit modal and submits update', async () => {
    const updateSpy = vi.spyOn(apiClient, 'updateTransaction').mockResolvedValue({ success: true } as any);

    render(<TransactionsView />);

    // Switch to Capital tab
    const capitalTabBtn = await screen.findByRole('button', { name: /^Capital/i });
    fireEvent.click(capitalTabBtn);

    // Verify Capital table is displayed
    expect(await screen.findByText('Capital injection to pare down cost')).toBeInTheDocument();

    // Click Edit button on the first capital row
    const editBtns = screen.getAllByRole('button', { name: /Edit capital entry/i });
    expect(editBtns.length).toBe(mockCapital.length);
    fireEvent.click(editBtns[0]);

    // Edit modal should open prefilled
    expect(await screen.findByText('Edit Capital Entry')).toBeInTheDocument();
    const remarksInput = screen.getByLabelText(/Edit Capital Remarks/i);
    expect(remarksInput).toHaveValue('Capital injection to pare down cost');

    // Change remarks
    fireEvent.change(remarksInput, { target: { value: 'Updated injection remarks' } });

    // Submit form
    const saveBtn = screen.getByRole('button', { name: /Save Changes/i });
    fireEvent.click(saveBtn);

    // Verify updateTransaction called with capital payload
    await waitFor(() => {
      expect(updateSpy).toHaveBeenCalledWith('capital', expect.objectContaining({
        id: 101,
        broker: 'Saxo',
        remarks: 'Updated injection remarks',
      }));
    });
  });

  it('confirms and calls deleteTransaction on Capital entry deletion', async () => {
    const deleteSpy = vi.spyOn(apiClient, 'deleteTransaction').mockResolvedValue({ ok: true } as any);
    const confirmSpy = vi.spyOn(window, 'confirm').mockReturnValue(true);

    render(<TransactionsView />);

    // Switch to Capital tab
    const capitalTabBtn = await screen.findByRole('button', { name: /^Capital/i });
    fireEvent.click(capitalTabBtn);

    const deleteBtns = await screen.findAllByRole('button', { name: /Delete capital entry/i });
    fireEvent.click(deleteBtns[0]);

    expect(confirmSpy).toHaveBeenCalled();
    expect(deleteSpy).toHaveBeenCalledWith('capital', { id: 101 });
  });

  it('renders Costs Actions column, opens Edit modal and submits updateTransCost', async () => {
    const updateCostSpy = vi.spyOn(apiClient, 'updateTransCost').mockResolvedValue({ id: 201 } as any);

    render(<TransactionsView />);

    // Switch to Costs tab
    const costsTabBtn = await screen.findByRole('button', { name: /^Costs/i });
    fireEvent.click(costsTabBtn);

    // Verify Cost table is displayed
    expect(await screen.findByText('Broker execution fee')).toBeInTheDocument();

    // Click Edit button on the cost row
    const editCostBtn = screen.getByRole('button', { name: /Edit cost entry/i });
    fireEvent.click(editCostBtn);

    // Edit modal should open
    expect(await screen.findByText('Edit Transaction Cost Entry')).toBeInTheDocument();
    const remarksInput = screen.getByLabelText(/Edit Cost Remarks/i);
    expect(remarksInput).toHaveValue('Broker execution fee');

    // Change remarks
    fireEvent.change(remarksInput, { target: { value: 'Custodian fee revised' } });

    // Submit form
    const saveBtn = screen.getByRole('button', { name: /Save Changes/i });
    fireEvent.click(saveBtn);

    // Verify updateTransCost called with payload
    await waitFor(() => {
      expect(updateCostSpy).toHaveBeenCalledWith(201, expect.objectContaining({
        cost_type: 'commission',
        remarks: 'Custodian fee revised',
      }));
    });
  });

  it('confirms and calls deleteTransCost on Cost entry deletion', async () => {
    const deleteCostSpy = vi.spyOn(apiClient, 'deleteTransCost').mockResolvedValue({ ok: true } as any);
    const confirmSpy = vi.spyOn(window, 'confirm').mockReturnValue(true);

    render(<TransactionsView />);

    // Switch to Costs tab
    const costsTabBtn = await screen.findByRole('button', { name: /^Costs/i });
    fireEvent.click(costsTabBtn);

    const deleteCostBtn = await screen.findByRole('button', { name: /Delete cost entry/i });
    fireEvent.click(deleteCostBtn);

    expect(confirmSpy).toHaveBeenCalled();
    expect(deleteCostSpy).toHaveBeenCalledWith(201);
  });

  it('renders Adjust Capital modal with title "Adjust Capital" and submit button "Save"', async () => {
    const createCapSpy = vi.spyOn(apiClient, 'createCapital').mockResolvedValue({ status: 'success', id: 999 } as any);

    render(<TransactionsView />);

    // Switch to Capital tab
    const capitalTabBtn = await screen.findByRole('button', { name: /^Capital/i });
    fireEvent.click(capitalTabBtn);

    // Open Adjust Capital modal
    const adjustCapBtn = await screen.findByRole('button', { name: /Adjust capital/i });
    fireEvent.click(adjustCapBtn);

    // Verify modal title is "Adjust Capital"
    expect(await screen.findByText('Adjust Capital')).toBeInTheDocument();

    // Verify submit button is "Save"
    const saveBtn = screen.getByRole('button', { name: 'Save' });
    expect(saveBtn).toBeInTheDocument();

    fireEvent.click(saveBtn);
    await waitFor(() => {
      expect(createCapSpy).toHaveBeenCalled();
    });
  });

  it('renders Record Cost modal with submit button "Save"', async () => {
    const createCostSpy = vi.spyOn(apiClient, 'createTransCost').mockResolvedValue({ id: 888 } as any);

    render(<TransactionsView />);

    // Switch to Costs tab
    const costsTabBtn = await screen.findByRole('button', { name: /^Costs/i });
    fireEvent.click(costsTabBtn);

    // Open New cost modal
    const newCostBtn = await screen.findByRole('button', { name: /New cost/i });
    fireEvent.click(newCostBtn);

    // Verify modal title is "Record Transaction Cost"
    expect(await screen.findByText('Record Transaction Cost')).toBeInTheDocument();

    // Verify submit button is "Save"
    const saveBtn = screen.getByRole('button', { name: 'Save' });
    expect(saveBtn).toBeInTheDocument();

    fireEvent.click(saveBtn);
    await waitFor(() => {
      expect(createCostSpy).toHaveBeenCalled();
    });
  });

  it('correctly displays FX capital transactions with positive amount as DEPOSIT and negative as WITHDRAWAL', async () => {
    render(<TransactionsView />);

    // Switch to Capital tab
    const capitalTabBtn = await screen.findByRole('button', { name: /^Capital/i });
    fireEvent.click(capitalTabBtn);

    // Verify FX positive inflow leg is rendered with '+' sign and 'DEPOSIT' flow type badge
    expect(await screen.findByText('+$15,391.02')).toBeInTheDocument();
    expect(screen.getByText('-$20,000.00')).toBeInTheDocument();

    // Verify badges
    const depositBadges = screen.getAllByText('DEPOSIT');
    expect(depositBadges.length).toBeGreaterThan(0);
    const withdrawalBadges = screen.getAllByText('WITHDRAWAL');
    expect(withdrawalBadges.length).toBeGreaterThan(0);
  });

  it('defaults Capital tab to List mode, showing clean list mode badge and flat records', async () => {
    localStorage.removeItem('alpha_insight_capital_view_mode');
    render(<TransactionsView />);

    const capitalTabBtn = await screen.findByRole('button', { name: /^Capital/i });
    fireEvent.click(capitalTabBtn);

    // List mode is default
    expect(await screen.findByText('Clean List Mode')).toBeInTheDocument();
    expect(screen.getByText(/capital transfers/i)).toBeInTheDocument();
  });

  it('switches Capital tab to Grouped mode with default chips (Broker, Account Type, Currency) and aggregated metrics', async () => {
    localStorage.removeItem('alpha_insight_capital_view_mode');
    render(<TransactionsView />);

    const capitalTabBtn = await screen.findByRole('button', { name: /^Capital/i });
    fireEvent.click(capitalTabBtn);

    // Click Grouped button in Capital toolbar
    const groupedBtns = screen.getAllByRole('button', { name: /Grouped/i });
    fireEvent.click(groupedBtns[groupedBtns.length - 1]);

    // Grouping toolbar chips container
    const chipContainer = await screen.findByTestId('cap-group-chips-container');
    expect(chipContainer).toBeInTheDocument();
    expect(chipContainer).toHaveTextContent('Broker');
    expect(chipContainer).toHaveTextContent('Account Type');
    expect(chipContainer).toHaveTextContent('Currency');

    // Available chips
    expect(screen.getByRole('button', { name: /Date/i })).toBeInTheDocument();

    // Group headers should appear in ascending order of grouping fields (Broker -> Account Type -> Currency)
    const groupHeaders = screen.getAllByTestId(/^cap-group-header-/);
    expect(groupHeaders.length).toBe(3);
    expect(groupHeaders[0]).toHaveTextContent(/Kim Eng.*C.*USD/);
    expect(groupHeaders[1]).toHaveTextContent(/Saxo.*M.*SGD/);
    expect(groupHeaders[2]).toHaveTextContent(/Saxo.*M.*USD/);

    // Verify financial subtotal aggregations:
    // Saxo M SGD has +$30,000 (deposit) and -$20,000 (withdrawal) => Net +$10,000.00
    expect(screen.getByText('+S$30,000.00')).toBeInTheDocument();
    expect(screen.getByText('-$20,000.00')).toBeInTheDocument();
    expect(screen.getByText('+S$10,000.00')).toBeInTheDocument();

    // Saxo M USD has +$15,391.02 (deposit) => Net +$15,391.02
    expect(screen.getAllByText('+$15,391.02').length).toBeGreaterThan(0);
  });

  it('supports collapsing and expanding individual groups and Collapse All toggle', async () => {
    localStorage.removeItem('alpha_insight_capital_view_mode');
    render(<TransactionsView />);

    const capitalTabBtn = await screen.findByRole('button', { name: /^Capital/i });
    fireEvent.click(capitalTabBtn);

    const groupedBtns = screen.getAllByRole('button', { name: /Grouped/i });
    fireEvent.click(groupedBtns[groupedBtns.length - 1]);

    // Initial state: details visible
    expect(await screen.findByText('Capital injection to pare down cost')).toBeInTheDocument();

    // Click Collapse All
    const collapseAllBtn = screen.getByRole('button', { name: /Collapse All/i });
    fireEvent.click(collapseAllBtn);

    // Remarks should now be hidden
    expect(screen.queryByText('Capital injection to pare down cost')).not.toBeInTheDocument();

    // Click Expand All
    const expandAllBtn = screen.getByRole('button', { name: /Expand All/i });
    fireEvent.click(expandAllBtn);

    // Remarks should be visible again
    expect(await screen.findByText('Capital injection to pare down cost')).toBeInTheDocument();
  });

  it('allows adding Date to grouping and resetting back to default', async () => {
    localStorage.removeItem('alpha_insight_capital_view_mode');
    render(<TransactionsView />);

    const capitalTabBtn = await screen.findByRole('button', { name: /^Capital/i });
    fireEvent.click(capitalTabBtn);

    const groupedBtns = screen.getAllByRole('button', { name: /Grouped/i });
    fireEvent.click(groupedBtns[groupedBtns.length - 1]);

    // Add Date from Available
    const addDateBtn = screen.getByTitle(/Click or drag into container to group by Date/i);
    fireEvent.click(addDateBtn);

    const chipContainer = screen.getByTestId('cap-group-chips-container');
    expect(chipContainer).toHaveTextContent('Date');

    // Reset button should now be visible
    const resetBtn = screen.getByTitle(/Reset to default/i);
    expect(resetBtn).toBeInTheDocument();
    fireEvent.click(resetBtn);

    // Restores default chips
    expect(chipContainer).not.toHaveTextContent('Date');
  });

  it('defaults Costs tab to List mode, showing clean list mode badge and flat cost records', async () => {
    localStorage.removeItem('alpha_insight_cost_view_mode');
    render(<TransactionsView />);

    const costsTabBtn = await screen.findByRole('button', { name: /^Costs/i });
    fireEvent.click(costsTabBtn);

    // List mode is default
    expect(await screen.findByText('Clean List Mode')).toBeInTheDocument();
    expect(screen.getByText(/transaction costs/i)).toBeInTheDocument();
  });

  it('switches Costs tab to Grouped mode with default chips (Cost Type, Currency) and aggregated totals in ascending order', async () => {
    localStorage.removeItem('alpha_insight_cost_view_mode');
    const richCosts = [
      { id: 301, user_id: 1, cost_type: 'borrow_fee', amount: 216.0, currency: 'SGD', date: '2026-08-03T00:00:00', remarks: 'Interest 1' },
      { id: 302, user_id: 1, cost_type: 'borrow_fee', amount: 164.0, currency: 'USD', date: '2026-08-10T00:00:00', remarks: 'Interest 2' },
      { id: 303, user_id: 1, cost_type: 'borrow_fee', amount: 100.0, currency: 'SGD', date: '2026-08-15T00:00:00', remarks: 'Interest 3' },
      { id: 304, user_id: 1, cost_type: 'commission', amount: 15.5, currency: 'SGD', date: '2026-07-07T00:00:00', remarks: 'Execution fee' },
    ];
    vi.spyOn(apiClient, 'getTransCosts').mockResolvedValue(richCosts as any);

    render(<TransactionsView />);

    const costsTabBtn = await screen.findByRole('button', { name: /^Costs/i });
    fireEvent.click(costsTabBtn);

    // Click Grouped button in Costs toolbar
    const groupedBtns = screen.getAllByRole('button', { name: /Grouped/i });
    fireEvent.click(groupedBtns[groupedBtns.length - 1]);

    // Grouping toolbar chips container
    const chipContainer = await screen.findByTestId('cost-group-chips-container');
    expect(chipContainer).toBeInTheDocument();
    expect(chipContainer).toHaveTextContent('Cost Type');
    expect(chipContainer).toHaveTextContent('Currency');

    // Available chips
    expect(screen.getByRole('button', { name: /Date/i })).toBeInTheDocument();

    // Verify group headers appear in ascending order (BORROW FEE SGD -> BORROW FEE USD -> COMMISSION SGD)
    const costHeaders = screen.getAllByTestId(/^cost-group-header-/);
    expect(costHeaders.length).toBe(3);
    expect(costHeaders[0]).toHaveTextContent(/BORROW FEE.*SGD/);
    expect(costHeaders[1]).toHaveTextContent(/BORROW FEE.*USD/);
    expect(costHeaders[2]).toHaveTextContent(/COMMISSION.*SGD/);

    // Verify subtotal aggregations:
    // BORROW FEE SGD: 216 + 100 = 316.00 SGD
    expect(screen.getByText('-S$316.00')).toBeInTheDocument();
    // BORROW FEE USD: 164.00 USD
    expect(screen.getAllByText('-$164.00').length).toBeGreaterThan(0);
    // COMMISSION SGD: 15.50 SGD
    expect(screen.getByText('-S$15.50')).toBeInTheDocument();
  });

  it('supports collapsing and expanding individual cost groups and Collapse All toggle', async () => {
    localStorage.removeItem('alpha_insight_cost_view_mode');
    const richCosts = [
      { id: 301, user_id: 1, cost_type: 'borrow_fee', amount: 216.0, currency: 'SGD', date: '2026-08-03T00:00:00', remarks: 'Margin interest SGD' },
    ];
    vi.spyOn(apiClient, 'getTransCosts').mockResolvedValue(richCosts as any);

    render(<TransactionsView />);

    const costsTabBtn = await screen.findByRole('button', { name: /^Costs/i });
    fireEvent.click(costsTabBtn);

    const groupedBtns = screen.getAllByRole('button', { name: /Grouped/i });
    fireEvent.click(groupedBtns[groupedBtns.length - 1]);

    // Initial state: child record remarks visible
    expect(await screen.findByText('Margin interest SGD')).toBeInTheDocument();

    // Click Collapse All
    const collapseAllBtn = screen.getByRole('button', { name: /Collapse All/i });
    fireEvent.click(collapseAllBtn);

    // Remarks should now be hidden
    expect(screen.queryByText('Margin interest SGD')).not.toBeInTheDocument();

    // Click Expand All
    const expandAllBtn = screen.getByRole('button', { name: /Expand All/i });
    fireEvent.click(expandAllBtn);

    // Remarks should be visible again
    expect(await screen.findByText('Margin interest SGD')).toBeInTheDocument();
  });

  it('allows adding Date to cost grouping and resetting back to default', async () => {
    localStorage.removeItem('alpha_insight_cost_view_mode');
    render(<TransactionsView />);

    const costsTabBtn = await screen.findByRole('button', { name: /^Costs/i });
    fireEvent.click(costsTabBtn);

    const groupedBtns = screen.getAllByRole('button', { name: /Grouped/i });
    fireEvent.click(groupedBtns[groupedBtns.length - 1]);

    // Add Date from Available
    const addDateBtn = screen.getByTitle(/Click or drag into container to group by Date/i);
    fireEvent.click(addDateBtn);

    const chipContainer = screen.getByTestId('cost-group-chips-container');
    expect(chipContainer).toHaveTextContent('Date');

    // Reset button should now be visible
    const resetBtn = screen.getByTitle(/Reset to default/i);
    expect(resetBtn).toBeInTheDocument();
    fireEvent.click(resetBtn);

    // Restores default chips
    expect(chipContainer).not.toHaveTextContent('Date');
  });

  it('renders dynamic combobox in New Cost Ticket with datalist and allows keying in new cost type like Margin Cost', async () => {
    const createCostSpy = vi.spyOn(apiClient, 'createTransCost').mockResolvedValue({ id: 202 } as any);

    render(<TransactionsView />);

    const costsTabBtn = await screen.findByRole('button', { name: /^Costs/i });
    fireEvent.click(costsTabBtn);

    // Click "New cost" button
    const newCostBtn = await screen.findByRole('button', { name: /New cost/i });
    fireEvent.click(newCostBtn);

    // Verify combobox input exists and links to datalist
    const costTypeInput = screen.getByTestId('new-cost-type-input');
    expect(costTypeInput).toBeInTheDocument();
    expect(costTypeInput).toHaveAttribute('list', 'cost-types-datalist');

    // Verify datalist exists in DOM with distinct options
    const datalist = document.getElementById('cost-types-datalist');
    expect(datalist).toBeInTheDocument();
    const options = Array.from(datalist?.querySelectorAll('option') || []).map((o) => o.getAttribute('value'));
    expect(options).toContain('Margin Cost');
    expect(options).toContain('commission');
    expect(options).toContain('Borrow Fee');

    // Key in a custom cost type
    fireEvent.change(costTypeInput, { target: { value: 'Margin Cost' } });
    expect(costTypeInput).toHaveValue('Margin Cost');

    // Submit cost ticket
    const submitBtn = screen.getByRole('button', { name: /^Save$/i });
    fireEvent.click(submitBtn);

    await waitFor(() => {
      expect(createCostSpy).toHaveBeenCalledWith(
        expect.objectContaining({
          cost_type: 'Margin Cost',
        })
      );
    });
  });

  it('renders dynamic combobox in Edit Cost modal and allows editing to a new custom cost type', async () => {
    const updateCostSpy = vi.spyOn(apiClient, 'updateTransCost').mockResolvedValue({ id: 201 } as any);

    render(<TransactionsView />);

    const costsTabBtn = await screen.findByRole('button', { name: /^Costs/i });
    fireEvent.click(costsTabBtn);

    // Click edit on first cost
    const editBtns = await screen.findAllByRole('button', { name: /Edit cost entry/i });
    fireEvent.click(editBtns[0]);

    // Verify edit combobox input
    const editInput = screen.getByTestId('edit-cost-type-input');
    expect(editInput).toBeInTheDocument();
    expect(editInput).toHaveAttribute('list', 'cost-types-datalist');

    // Key in "Margin Cost"
    fireEvent.change(editInput, { target: { value: 'Margin Cost' } });
    expect(editInput).toHaveValue('Margin Cost');

    // Save changes
    const saveBtn = screen.getByRole('button', { name: /Save Changes/i });
    fireEvent.click(saveBtn);

    await waitFor(() => {
      expect(updateCostSpy).toHaveBeenCalledWith(
        201,
        expect.objectContaining({
          cost_type: 'Margin Cost',
        })
      );
    });
  });
});

