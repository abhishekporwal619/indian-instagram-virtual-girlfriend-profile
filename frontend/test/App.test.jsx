import { describe, it, expect, vi, beforeEach } from 'vitest';
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import App from '../src/App.jsx';
import { api } from '../src/api.js';

vi.mock('../src/api.js', () => ({
  assetUrl: (p) => p || '',
  api: {
    health: vi.fn(async () => ({ consistency_threshold: 0.75, feature_video: true })),
    personas: vi.fn(async () => [{ slug: 'aria', display_name: 'Aria', account_handle: '@aria', active: true }]),
    queue: vi.fn(async () => [{
      queue_id: 'q-1',
      content_item_id: 'c-1',
      persona_slug: 'aria',
      kind: 'caption',
      caption: 'Review this caption',
      consistency_score: 0.9,
      disclosure: true,
      expired: false,
      remaining_seconds: 3600,
    }]),
    content: vi.fn(async () => []),
    metrics: vi.fn(async () => [{ metric: 'drafts', value: 12 }]),
    schedules: vi.fn(async () => []),
    automationMode: vi.fn(async () => ({ mode: 'assisted', options: ['manual', 'assisted'], scheduled_drafts_enabled: true, approval_required: true, unattended_publish: false })),
    setAutomationMode: vi.fn(async () => ({ ok: true, mode: 'manual' })),
  },
}));

vi.mock('../src/JobMonitor.jsx', () => ({ default: () => null }));

describe('App dashboard smoke tests', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it('renders the studio navigation tabs', async () => {
    render(<App />);
    const nav = await screen.findByRole('navigation', { name: 'Studio sections' });
    for (const name of ['Overview', 'Personas', 'Approval queue', 'Content', 'Inbox', 'Audit log', 'System']) {
      expect(within(nav).getByRole('button', { name: new RegExp(name) })).toBeInTheDocument();
    }
  });

  it('fetches mocked /api/metrics and renders the metric', async () => {
    render(<App />);
    await waitFor(() => expect(api.metrics).toHaveBeenCalledTimes(1));
    expect(await screen.findByText('drafts')).toBeInTheDocument();
    expect(screen.getByText('12')).toBeInTheDocument();
  });

  it('shows approval queue items after selecting the tab', async () => {
    render(<App />);
    fireEvent.click(await screen.findByRole('button', { name: /Approval queue/ }));
    expect(await screen.findByText('Review this caption')).toBeInTheDocument();
    expect(screen.getByRole('checkbox', { name: 'select c-1' })).toBeInTheDocument();
  });

  it('marks the active tab for keyboard and assistive users', async () => {
    render(<App />);
    const overview = await screen.findByRole('button', { name: 'Overview' });
    expect(overview).toHaveAttribute('aria-current', 'page');
    expect(screen.getByRole('button', { name: /Color theme: day\. Change theme/ }))
      .toHaveAttribute('aria-expanded', 'false');
  });

  it('lets the operator switch between manual and assisted mode without auto-publishing', async () => {
    render(<App />);
    fireEvent.click(await screen.findByRole('button', { name: /Schedule/ }));
    expect(await screen.findByText('Operating mode')).toBeInTheDocument();
    expect(screen.getByText(/no unattended-publish mode/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Manual' }));
    await waitFor(() => expect(api.setAutomationMode).toHaveBeenCalledWith('manual'));
  });
});
