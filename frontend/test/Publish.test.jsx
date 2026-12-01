import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import Publish from '../src/Publish.jsx';
import { api } from '../src/api.js';

vi.mock('../src/api.js', () => ({
  // Mirrors the real helper: strips a leading `assets/` (or `/assets/`) and re-prefixes it,
  // so both DB paths and backend-returned /assets URLs resolve to one URL.
  assetUrl: (p) => (p ? `/assets/${String(p).replace(/\\/g, '/').replace(/^\/?assets\//, '')}` : ''),
  api: {
    publishReady: vi.fn(),
    publishPacket: vi.fn(),
    publishManual: vi.fn(),
    publishPairingPlan: vi.fn(),
    publishPairing: vi.fn(),
    contentPreview: vi.fn(),
  },
}));

const ready = (over = {}) => ({
  items: [
    {
      id: 'c-1', kind: 'image', persona: 'aria', caption_preview: 'Delhi rooftop',
      thumb: '/assets/media/p.png', approved_at: '2026-11-30T10:00:00+00:00',
      ready: true, reasons: [], ...over,
    },
  ],
  lanes: {
    manual: { state: 'active', detail: 'You post in your own browser.' },
    graph_api: { state: 'dry_run', detail: 'Builds the payload and sends nothing.' },
    browser_automation: { state: 'not_implemented', detail: 'Blocked by publishing policy.' },
  },
  dry_run: true,
});

const packet = {
  id: 'c-1',
  persona: { slug: 'aria', name: 'Aria', handle: '@aria' },
  caption: 'Delhi rooftop\n\nAI-generated character',
  has_disclosure: true,
  blocked: [],
  media: { url: '/assets/media/p.png', filename: 'p.png', bytes: 2048, sha256: 'a'.repeat(64) },
  extras: [{ kind: 'c2pa', url: '/assets/media/p.png.c2pa.json', filename: 'p.png.c2pa.json' }],
  steps: ['Download', 'Copy caption', 'Post', 'Paste permalink'],
  post_url: 'https://www.instagram.com/',
  already_published_as: null,
};

const emptyPlan = { pairs: [], unmatched: [], available_images: 0, note: '' };

beforeEach(() => {
  api.publishReady.mockResolvedValue(ready());
  api.publishPairingPlan.mockResolvedValue(emptyPlan);
  api.publishPairing.mockResolvedValue({ applied: [], count: 0 });
  api.publishPacket.mockResolvedValue(packet);
  api.publishManual.mockResolvedValue({ published_as: 'manual:https://x/', already_recorded: false });
});

afterEach(() => { vi.clearAllMocks(); });

describe('Publish workbench', () => {
  it('shows which publishing lanes are open and which are blocked', async () => {
    render(<Publish />);
    expect(await screen.findByText(/Approved drafts \(1\)/)).toBeTruthy();
    expect(screen.getByText('manual')).toBeTruthy();
    expect(screen.getByText('graph api')).toBeTruthy();
    expect(screen.getByText('browser automation')).toBeTruthy();
    expect(screen.getByText('Blocked by publishing policy.')).toBeTruthy();
  });

  it('marks an item blocked when media is missing and cannot be prepared', async () => {
    api.publishReady.mockResolvedValue(ready({
      thumb: null, ready: false, reasons: ['media missing on disk'],
    }));
    render(<Publish />);
    const btn = await screen.findByRole('button', { name: 'Unavailable' });
    expect(btn).toBeDisabled();
    expect(screen.getByText('Blocked')).toBeTruthy();
    expect(screen.getByText('Image file is missing')).toBeTruthy();
  });

  it('builds the packet with caption, download and steps, then records the permalink', async () => {
    const onChanged = vi.fn();
    render(<Publish onChanged={onChanged} />);
    fireEvent.click(await screen.findByRole('button', { name: 'Build packet' }));

    const panel = await screen.findByTestId('publish-packet');
    expect(panel.textContent).toContain('AI-generated character');
    expect(panel.textContent).toContain('AI disclosure included');
    expect(screen.getByRole('link', { name: 'Download media' }).getAttribute('href')).toBe('/assets/media/p.png');
    expect(screen.getByRole('link', { name: 'Open Instagram' }).getAttribute('href')).toBe('https://www.instagram.com/');

    const recordBtn = screen.getByRole('button', { name: 'Mark as posted' });
    expect(recordBtn).toBeDisabled();  // no permalink typed yet
    fireEvent.change(screen.getByLabelText('post permalink'), {
      target: { value: 'https://www.instagram.com/p/CabcDEF123/' },
    });
    fireEvent.click(recordBtn);
    await waitFor(() => expect(api.publishManual).toHaveBeenCalledWith({
      content_item_id: 'c-1',
      url: 'https://www.instagram.com/p/CabcDEF123/',
      note: '',
    }));
    await waitFor(() => expect(onChanged).toHaveBeenCalled());
  });

  it('shows the packet as the post it will become', async () => {
    api.contentPreview.mockResolvedValue({
      id: 'c-1', kind: 'image', status: 'approved',
      created_at: '2026-11-30T10:00:00+00:00',
      persona: { slug: 'aria', handle: '@aria', name: 'Aria', avatar: '' },
      media: { url: '/assets/media/p.png', filename: 'p.png' },
      caption: 'Delhi rooftop\n\nAI-generated character',
      has_disclosure: true, permalink: '', published: false,
      readings: [], reading: null, reading_count: 0, handoff_required: true,
    });
    render(<Publish />);
    fireEvent.click(await screen.findByRole('button', { name: 'Build packet' }));

    const panel = await screen.findByTestId('publish-packet');
    await waitFor(() => expect(panel.querySelector('.ig-card')).toBeTruthy());
    expect(panel.textContent).toContain('How it will look on Instagram');
    expect(panel.querySelector('.ig-handle').textContent).toBe('@aria');
    // A not-yet-posted packet must not display engagement.
    expect(panel.querySelector('.ig-likes').textContent).toMatch(/not posted yet/i);
  });

  it('keeps recording disabled when the packet is blocked', async () => {
    api.publishPacket.mockResolvedValue({ ...packet, blocked: ['disclosure missing from caption'] });
    render(<Publish />);
    fireEvent.click(await screen.findByRole('button', { name: 'Build packet' }));
    expect(await screen.findByText(/Blocked: disclosure missing from caption/)).toBeTruthy();
    fireEvent.change(screen.getByLabelText('post permalink'), {
      target: { value: 'https://www.instagram.com/p/CabcDEF123/' },
    });
    expect(screen.getByRole('button', { name: 'Mark as posted' })).toBeDisabled();
  });

  it('offers to pair approved captions that have no image, after confirmation', async () => {
    api.publishPairingPlan.mockResolvedValue({
      pairs: [{ caption_id: 'k-1', image_id: 'i-1', persona: 'aria',
                caption_preview: 'The ink still smells of rain', image_status: 'draft' }],
      unmatched: [], available_images: 3, note: '',
    });
    api.publishPairing.mockResolvedValue({ applied: [{ caption_id: 'k-1' }], count: 1 });
    const onChanged = vi.fn();
    render(<Publish onChanged={onChanged} />);

    const card = await screen.findByTestId('pairing-card');
    expect(card.textContent).toContain('Captions that need an image (1)');
    expect(api.publishPairing).not.toHaveBeenCalled();  // nothing written on render

    fireEvent.click(screen.getByRole('button', { name: 'Pair with images' }));
    expect(screen.getByText(/The ink still smells of rain/)).toBeTruthy();
    expect(api.publishPairing).not.toHaveBeenCalled();  // still only a preview

    fireEvent.click(screen.getByRole('button', { name: 'Apply pairing (1)' }));
    await waitFor(() => expect(api.publishPairing).toHaveBeenCalledWith({}));
    await waitFor(() => expect(onChanged).toHaveBeenCalled());
  });

  it('links a blocked item back to Content instead of leaving the reason in the caption cell', async () => {
    api.publishReady.mockResolvedValue(ready({
      thumb: null, ready: false, reasons: ['media missing on disk'],
    }));
    const onFindItem = vi.fn();
    render(<Publish onFindItem={onFindItem} />);
    fireEvent.click(await screen.findByRole('button', { name: 'Find item' }));
    expect(onFindItem).toHaveBeenCalledWith('c-1');
  });

  it('reloads when the header refresh changes the token, with no second Refresh button', async () => {
    const { rerender } = render(<Publish reloadToken={0} />);
    await screen.findByText(/Approved drafts \(1\)/);
    expect(api.publishReady).toHaveBeenCalledTimes(1);
    rerender(<Publish reloadToken={1} />);
    await waitFor(() => expect(api.publishReady).toHaveBeenCalledTimes(2));
    expect(screen.queryByRole('button', { name: 'Refresh' })).toBeNull();
  });

  it('hides the pairing card when every approved caption already has media', async () => {
    render(<Publish />);
    await screen.findByText(/Approved drafts/);
    expect(screen.queryByTestId('pairing-card')).toBeNull();
  });
});
