import { demoBookingUrl } from '../src/config/links.js';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import App from '../src/app/App.jsx';
import { authApi } from '../src/features/auth/api.js';

const ownerSession = () => ({
  user: { id: 'owner', name: 'Actual Owner', email: 'owner@example.test', emailVerified: true },
  workspace: {
    id: 'workspace',
    businessName: 'Actual Cafe',
    industry: 'Cafe',
    onboardingStep: 'complete',
    branches: [],
  },
});

afterEach(() => {
  vi.restoreAllMocks();
  history.replaceState(null, '', '/');
});

it('opens the interactive product sample from the landing page', async () => {
  vi.spyOn(authApi, 'session').mockResolvedValue(ownerSession());
  history.replaceState(null, '', '/#/landing');
  render(<App />);
  expect(await screen.findByRole('link', { name: 'Open interactive demo' })).toHaveAttribute(
    'href',
    '/preview/?lang=en#/dashboard',
  );
  expect(screen.queryByRole('link', { name: 'Book a personalized walkthrough' })).toBeNull();
});

it('accepts an explicitly configured HTTPS booking destination', () => {
  expect(demoBookingUrl('https://example.test/booking')).toBe('https://example.test/booking');
  expect(demoBookingUrl('invalid')).toBeNull();
  expect(demoBookingUrl('http://example.test/booking')).toBeNull();
});

it('shows an explicit unavailable notification state in production', async () => {
  vi.spyOn(authApi, 'session').mockResolvedValue(ownerSession());
  history.replaceState(null, '', '/#/dashboard');
  render(<App />);

  fireEvent.click(await screen.findByRole('button', { name: 'Notifications' }));

  expect(await screen.findByText('Notifications are not available yet')).toBeVisible();
  expect(screen.queryByText('You’re all caught up')).not.toBeInTheDocument();
});

it('uses the real connected identity in the production profile popover', async () => {
  vi.spyOn(authApi, 'session').mockResolvedValue(ownerSession());
  history.replaceState(null, '', '/#/dashboard');
  render(<App />);

  fireEvent.click(await screen.findByRole('button', { name: 'Profile' }));

  await waitFor(() => expect(screen.getAllByText('Actual Cafe').length).toBeGreaterThan(0));
  expect(screen.getAllByText('Actual Owner').length).toBeGreaterThan(0);
  expect(screen.queryByText('Sample workspace profile')).not.toBeInTheDocument();
});
