import React from 'react';
import { describe, it, expect } from 'vitest';
import { render, screen } from '@testing-library/react';
import '@testing-library/jest-dom';
import {
  ProviderFallbackBanner,
  isBillingOrQuotaWarning,
} from '../../frontend/src/components/common/ProviderFallbackBanner';

describe('ProviderFallbackBanner', () => {
  it('omits billing link for transient transport/disconnect provider errors', () => {
    const msg =
      'Google Gemini provider error: Server disconnected without sending a response. Operating in deterministic fallback mode.';
    expect(isBillingOrQuotaWarning(msg)).toBe(false);

    render(<ProviderFallbackBanner warning={msg} />);

    expect(screen.getByText(/AI Provider Service Notice:/i)).toBeInTheDocument();
    expect(screen.getByText(/Server disconnected without sending a response/i)).toBeInTheDocument();
    expect(screen.queryByRole('link', { name: /Manage Billing & Credits/i })).not.toBeInTheDocument();
  });

  it('shows billing link for 402 credit exhaustion and 429 quota errors', () => {
    const msg =
      'Google Gemini credits depleted (402 RESOURCE_EXHAUSTED). Operating in deterministic fallback mode.';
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
