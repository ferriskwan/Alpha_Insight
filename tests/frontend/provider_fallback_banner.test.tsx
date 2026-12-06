import React from 'react';
import { describe, it, expect } from 'vitest';
import { render, screen } from '@testing-library/react';
import '@testing-library/jest-dom';
import {
  ProviderFallbackBanner,
  isBillingOrQuotaWarning,
  isSpendCapWarning,
} from '../../frontend/src/components/common/ProviderFallbackBanner';

describe('ProviderFallbackBanner', () => {
  it('omits billing link for transient transport/disconnect provider errors', () => {
    const msg =
      'Google Gemini provider error: Server disconnected without sending a response. Operating in deterministic fallback mode.';
    expect(isBillingOrQuotaWarning(msg)).toBe(false);
    expect(isSpendCapWarning(msg)).toBe(false);

    render(<ProviderFallbackBanner warning={msg} />);

    expect(screen.getByText(/AI Provider Service Notice:/i)).toBeInTheDocument();
    expect(screen.getByText(/Server disconnected without sending a response/i)).toBeInTheDocument();
    expect(screen.queryByRole('link')).not.toBeInTheDocument();
  });

  it('routes 429 monthly spending cap warnings to https://ai.studio/spend with Manage Spend Cap link', () => {
    const msg =
      'Google Gemini monthly spending cap reached (429 RESOURCE_EXHAUSTED). Adjust your project spend cap in AI Studio. Operating in deterministic fallback mode.';
    expect(isSpendCapWarning(msg)).toBe(true);
    expect(isBillingOrQuotaWarning(msg)).toBe(true);

    render(<ProviderFallbackBanner warning={msg} />);

    expect(screen.getByText(/AI Provider Service Notice:/i)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /Manage Spend Cap/i })).toHaveAttribute(
      'href',
      'https://ai.studio/spend'
    );
  });

  it('routes compact spend cap warnings to https://ai.studio/spend', () => {
    const msg =
      'Google Gemini monthly spending cap reached (429 RESOURCE_EXHAUSTED). Operating in deterministic fallback mode.';
    render(<ProviderFallbackBanner warning={msg} compact />);

    expect(screen.getByText(/Provider Notice:/i)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /Manage Spend Cap/i })).toHaveAttribute(
      'href',
      'https://ai.studio/spend'
    );
  });

  it('shows billing link to https://ai.studio/projects for 402 credit exhaustion errors', () => {
    const msg =
      'Google Gemini credits depleted (402 RESOURCE_EXHAUSTED). Operating in deterministic fallback mode.';
    expect(isSpendCapWarning(msg)).toBe(false);
    expect(isBillingOrQuotaWarning(msg)).toBe(true);

    render(<ProviderFallbackBanner warning={msg} />);

    expect(screen.getByText(/AI Provider Service Notice:/i)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /Manage Billing & Credits/i })).toHaveAttribute(
      'href',
      'https://ai.studio/projects'
    );
  });

  it('supports compact mode and hides link for non-billing errors', () => {
    render(
      <ProviderFallbackBanner
        warning="Google Gemini provider error: Server disconnected without sending a response. Operating in deterministic fallback mode."
        compact
      />
    );
    expect(screen.getByText(/Provider Notice:/i)).toBeInTheDocument();
    expect(screen.queryByRole('link')).not.toBeInTheDocument();
  });

  it('renders nothing when warning is null or undefined', () => {
    const { container } = render(<ProviderFallbackBanner warning={null} />);
    expect(container.firstChild).toBeNull();
  });
});
