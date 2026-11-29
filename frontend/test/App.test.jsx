import { describe, it, expect, vi, beforeEach } from 'vitest';
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import App from '../src/App.jsx';
import { api, management } from '../src/api.js';

vi.mock('../src/api.js', () => ({
  assetUrl: (p) => p || '',
  management: {
    listIdentityKits: vi.fn(async () => []),
    runIdentityKitMatrix: vi.fn(async () => ({ job_count: 0, job_ids: [] })),
  },
  api: {
    authStatus: vi.fn(async () => ({ required: false })),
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
    schedulerState: vi.fn(async () => ({
      switch_armed: false,
      automation_mode: 'assisted',
      global_kill_switch: false,
      running: true,
      armed_jobs: 0,
      registered_jobs: 1,
      will_fire: false,
      jobs: [{ id: 'drafts:aria', next_run: null, armed: false }],
    })),
    setSchedulerArm: vi.fn(async (armed) => ({
      switch_armed: armed,
      automation_mode: 'assisted',
      global_kill_switch: false,
      running: true,
      armed_jobs: armed ? 1 : 0,
      registered_jobs: 1,
      will_fire: armed,
      jobs: [{ id: 'drafts:aria', next_run: armed ? '2026-11-30T09:00:00+00:00' : null, armed }],
    })),
  },
}));

vi.mock('../src/JobMonitor.jsx', () => ({ default: () => null }));

describe('PIN gate', () => {
  beforeEach(() => vi.clearAllMocks());

  it('blocks the dashboard until the local PIN is entered', async () => {
    api.authStatus.mockResolvedValueOnce({ required: true });
    render(<App />);
    expect(await screen.findByLabelText('Local studio PIN')).toBeInTheDocument();
    expect(api.personas).not.toHaveBeenCalled();
  });
});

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

  it('requires an explicit confirmation before arming the draft scheduler', async () => {
    render(<App />);
    fireEvent.click(await screen.findByRole('button', { name: /Schedule/ }));
    expect(await screen.findByText('Automatic draft generation')).toBeInTheDocument();
    const arm = await screen.findByRole('button', { name: 'Arm scheduler' });
    expect(arm).toBeDisabled();
    expect(api.setSchedulerArm).not.toHaveBeenCalled();
    fireEvent.click(screen.getByLabelText('Confirm arming the scheduler'));
    await waitFor(() => expect(arm).not.toBeDisabled());
    fireEvent.click(arm);
    await waitFor(() => expect(api.setSchedulerArm).toHaveBeenCalledWith(true));
    expect(await screen.findByRole('button', { name: 'Disarm scheduler' })).toBeInTheDocument();
  });

  it('routes the Identity tab to a visible kit view', async () => {
    management.listIdentityKits.mockResolvedValueOnce([{
      id: 'kit-1',
      persona_name: 'Aria',
      persona_slug: 'aria',
      version: 1,
      status: 'active',
      canonical_refs: { views: ['front.png', 'three_quarter.png', 'profile.png', 'neutral.png'] },
      matrix: { status: 'ok', shots: 12, passed: 12, matrix_pass: true, embedder: 'insightface-buffalo_l', missing_files: [] },
    }]);
    render(<App />);
    fireEvent.click(await screen.findByRole('button', { name: 'Identity' }));
    expect(await screen.findByText('Canonical refs')).toBeInTheDocument();
    expect(screen.getByText('Identity matrix')).toBeInTheDocument();
    expect(screen.getByText('4 sheets')).toBeInTheDocument();
    expect(screen.getByText('12/12 certified')).toBeInTheDocument();
  });

  it('labels publish as dry-run instead of claiming a live send', async () => {
    api.health.mockResolvedValueOnce({ dry_run: true, consistency_threshold: 0.75 });
    api.content.mockResolvedValueOnce([{ id: 'c-9', kind: 'caption', status: 'approved', caption: 'ready' }]);
    render(<App />);
    fireEvent.click(await screen.findByRole('button', { name: /Content/ }));
    expect(await screen.findByRole('button', { name: 'Dry-run publish' })).toBeInTheDocument();
    expect(screen.getByText(/nothing is sent to Instagram/)).toBeInTheDocument();
  });
});
