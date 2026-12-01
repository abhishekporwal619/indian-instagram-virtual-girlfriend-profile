import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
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
    publishReady: vi.fn(async () => ({
      items: [],
      lanes: {
        manual: { state: 'active', detail: 'You post in your own browser.' },
        graph_api: { state: 'dry_run', detail: 'Builds the payload and sends nothing.' },
        browser_automation: { state: 'not_implemented', detail: 'Blocked by publishing policy.' },
      },
      dry_run: true,
    })),
    publishPacket: vi.fn(async () => ({})),
    publishManual: vi.fn(async () => ({ published_as: 'manual:x', already_recorded: false })),
    publishPairingPlan: vi.fn(async () => ({ pairs: [], unmatched: [], available_images: 0, note: '' })),
    publishPairing: vi.fn(async () => ({ applied: [], count: 0 })),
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
    scheduleRuns: vi.fn(async () => []),
    updateSchedule: vi.fn(async () => ({ ok: true })),
    runScheduleNow: vi.fn(async () => ({ ok: true, items_created: 0 })),
    voiceStatus: vi.fn(async () => ({ enabled: true, mux: { available: true } })),
    voiceClips: vi.fn(async () => ({ clips: [{ name: 'clip.wav', path: 'assets/audio/clip.wav' }] })),
    voiceVideos: vi.fn(async () => ({ videos: [{ name: 'draft.mp4', path: 'assets/personas/draft.mp4' }] })),
    voicePreview: vi.fn(async () => ({ path: 'assets/audio/clip.wav', duration_s: 1 })),
    voiceMux: vi.fn(async () => ({
      path: 'assets/reels/reel-test.mp4',
      url: '/assets/reels/reel-test.mp4',
      size_bytes: 1234,
      probe: { duration_s: 3.12, audio_codec: 'aac' },
      message: 'Assembled locally on this machine. Nothing was uploaded, approved or published.',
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
    // The dashboard now keeps the active section in location.hash; without a
    // reset each test would inherit the previous one's tab.
    window.history.replaceState(null, '', '/');
  });

  afterEach(() => {
    window.history.replaceState(null, '', '/');
  });

  it('renders the studio navigation tabs', async () => {
    render(<App />);
    const nav = await screen.findByRole('navigation', { name: 'Studio sections' });
    for (const name of ['Overview', 'Personas', 'Approval queue', 'Content', 'Inbox']) {
      expect(within(nav).getByRole('button', { name: new RegExp(name) })).toBeInTheDocument();
    }
    // Settings groups start folded to keep the sidebar focused on daily work.
    fireEvent.click(within(nav).getByRole('button', { name: 'Manage sections' }));
    fireEvent.click(within(nav).getByRole('button', { name: 'System sections' }));
    for (const name of ['Audit log', 'System']) {
      expect(within(nav).getByRole('button', { name })).toBeInTheDocument();
    }
  });

  it('fetches mocked /api/metrics and renders the metric', async () => {
    render(<App />);
    await waitFor(() => expect(api.metrics).toHaveBeenCalledTimes(1));
    // KPI labels are humanised: the raw key `drafts` is never shown to a user.
    expect(await screen.findByText('Drafts')).toBeInTheDocument();
    expect(screen.queryByText('drafts')).not.toBeInTheDocument();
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
    expect(screen.getByRole('button', { name: /Color theme: Light\. Change theme/ }))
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

  it('requires an explicit confirmation before turning on automatic drafts', async () => {
    render(<App />);
    fireEvent.click(await screen.findByRole('button', { name: /Schedule/ }));
    expect(await screen.findByText('Automatic drafts')).toBeInTheDocument();
    const arm = await screen.findByRole('button', { name: 'Turn on automatic drafts' });
    expect(arm).toBeDisabled();
    expect(api.setSchedulerArm).not.toHaveBeenCalled();
    fireEvent.click(screen.getByLabelText('Confirm turning on automatic drafts'));
    await waitFor(() => expect(arm).not.toBeDisabled());
    fireEvent.click(arm);
    await waitFor(() => expect(api.setSchedulerArm).toHaveBeenCalledWith(true));
    expect(await screen.findByRole('button', { name: 'Turn off automatic drafts' })).toBeInTheDocument();
  });

  it('shows one plain empty state when the approval queue is empty', async () => {
    api.queue.mockResolvedValueOnce([]);
    render(<App />);
    fireEvent.click(await screen.findByRole('button', { name: /Approval queue/ }));
    expect(await screen.findByText("You're all caught up.")).toBeInTheDocument();
    expect(screen.queryByText('No drafts awaiting review')).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Batch approve' })).not.toBeInTheDocument();
    expect(screen.queryByRole('table')).not.toBeInTheDocument();
  });

  it('filters content by status and hides the posted-as column when unused', async () => {
    api.content.mockResolvedValueOnce([
      { id: 'a', kind: 'caption', status: 'approved', caption: 'approved caption' },
      { id: 'b', kind: 'caption', status: 'rejected', caption: 'rejected caption' },
    ]);
    render(<App />);
    fireEvent.click(await screen.findByRole('button', { name: /Content/ }));
    expect(await screen.findByText('approved caption')).toBeInTheDocument();
    expect(screen.queryByText('posted as')).not.toBeInTheDocument();
    fireEvent.change(screen.getByLabelText('Filter by status'), { target: { value: 'rejected' } });
    expect(await screen.findByText('rejected caption')).toBeInTheDocument();
    expect(screen.queryByText('approved caption')).not.toBeInTheDocument();
    expect(screen.getByText('Showing 1 of 1')).toBeInTheDocument();
  });

  it('shows a readable schedule time instead of a raw ISO timestamp', async () => {
    api.schedulerState.mockResolvedValueOnce({
      switch_armed: true, global_kill_switch: false, running: true,
      armed_jobs: 1, registered_jobs: 1, will_fire: true, automation_mode: 'assisted',
      jobs: [{ id: 'drafts:aria', next_run: '2026-11-30T09:00:00+00:00', armed: true }],
    });
    render(<App />);
    fireEvent.click(await screen.findByRole('button', { name: /Schedule/ }));
    expect(await screen.findByText(/On · next check/)).toBeInTheDocument();
    expect(screen.queryByText('2026-11-30T09:00:00+00:00')).not.toBeInTheDocument();
  });

  it('routes the Identity tab to a visible kit view', async () => {
    management.listIdentityKits.mockResolvedValueOnce([{
      id: 'kit-1',
      persona_name: 'Aria',
      persona_slug: 'aria',
      version: 1,
      status: 'active',
      canonical_refs: { views: ['front.png', 'three_quarter.png', 'profile.png', 'neutral.png'] },
      matrix: { status: 'ok', shots: 12, passed: 12, matrix_pass: true, embedder: 'insightface-buffalo_l', missing_files: [], model_hash_verified: true },
    }]);
    render(<App />);
    fireEvent.click(await screen.findByRole('button', { name: 'Manage sections' }));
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

  it('assembles a local reel draft from a video and rendered voiceover', async () => {
    render(<App />);
    fireEvent.click(await screen.findByRole('button', { name: /Voice/ }));
    expect(await screen.findByRole('button', { name: 'Assemble reel MP4' })).toBeEnabled();
    expect(screen.getByLabelText('Video draft')).toHaveValue('assets/personas/draft.mp4');
    expect(screen.getByLabelText('Voiceover WAV')).toHaveValue('assets/audio/clip.wav');
    fireEvent.click(screen.getByRole('button', { name: 'Assemble reel MP4' }));
    expect(await screen.findByTestId('reel-assembly-result')).toBeInTheDocument();
    expect(api.voiceMux).toHaveBeenCalledWith(
      'assets/personas/draft.mp4', 'assets/audio/clip.wav',
    );
    expect(screen.getByLabelText('Assembled reel preview')).toHaveAttribute(
      'src', '/assets/reels/reel-test.mp4',
    );
    expect(screen.getByText(/Nothing was uploaded, approved or published/)).toBeInTheDocument();
  });
});
