import { describe, it, expect, vi, beforeEach } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import ReviewDrawer from '../src/ReviewDrawer.jsx';
import { api } from '../src/api.js';

vi.mock('../src/api.js', () => ({
  assetUrl: (p) => (p ? `/assets/${String(p).replace(/\\/g, '/').replace(/^\/?assets\//, '')}` : ''),
  api: {
    contentPreview: vi.fn(),
    contentLineage: vi.fn(),
    contentEdit: vi.fn(),
  },
}));

const content = {
  content_item_id: 'c-1',
  persona_slug: 'ananya-iyer',
  kind: 'image',
  payload_path: 'assets/media/p.png',
  consistency_score: 0.71,
  disclosure: true,
  disclosure_label_path: '',
};

const card = (over = {}) => ({
  id: 'c-1', kind: 'image', status: 'review', created_at: '2026-11-30T10:00:00+00:00',
  persona: { slug: 'ananya-iyer', handle: '@ananya.cooks', name: 'Ananya Iyer', avatar: '' },
  media: { url: '/assets/media/p.png', filename: 'p.png' },
  caption: 'filter coffee, then the ledger\n\nI\'m an AI-generated character — fictional, openly labeled.',
  has_disclosure: true, disclosure_line: 'AI-generated character',
  permalink: '', published: false, readings: [], reading: null, reading_count: 0,
  handoff_required: true,
  ...over,
});

const lineage = {
  original: { id: 'c-1', kind: 'image', status: 'review', caption: 'original caption' },
  versions: [{ id: 'c-1', kind: 'image', status: 'review', caption: 'original caption' }],
  edit_count: 1,
};

beforeEach(() => {
  api.contentPreview.mockResolvedValue(card());
  api.contentLineage.mockResolvedValue(lineage);
  api.contentEdit.mockResolvedValue({ id: 'c-2' });
});

describe('Review drawer', () => {
  it('opens on the post itself, not a form', async () => {
    render(<ReviewDrawer content={content} onClose={() => {}} onDecide={() => true} />);
    expect(await screen.findByText('How it will look on Instagram')).toBeTruthy();
    const igCard = document.querySelector('.ig-card');
    expect(igCard).toBeTruthy();
    expect(igCard.querySelector('.ig-handle').textContent).toBe('@ananya.cooks');
    expect(igCard.textContent).toMatch(/not posted yet/i);
  });

  it('fetches the preview with the content item id from the queue shape', async () => {
    render(<ReviewDrawer content={content} onClose={() => {}} onDecide={() => true} />);
    await waitFor(() => expect(api.contentPreview).toHaveBeenCalledWith('c-1'));
  });

  it('puts approve and reject under the card', async () => {
    render(<ReviewDrawer content={content} onClose={() => {}} onDecide={() => true} />);
    // The button lives inside the card footer, so the decision sits under the post.
    const approve = await screen.findByRole('button', { name: 'Approve this post' });
    expect(approve.closest('.ig-foot')).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Reject' })).toBeTruthy();
    // It stays disabled until the lineage load selects a version.
    await waitFor(() => expect(approve).not.toBeDisabled());
  });

  it('approves the selected version through the app, not the drawer', async () => {
    const onDecide = vi.fn().mockResolvedValue(true);
    const onClose = vi.fn();
    render(<ReviewDrawer content={content} onClose={onClose} onDecide={onDecide} />);

    const approve = await screen.findByRole('button', { name: 'Approve this post' });
    await waitFor(() => expect(approve).not.toBeDisabled());
    fireEvent.click(approve);

    await waitFor(() => expect(onDecide).toHaveBeenCalledWith('c-1', 'approve'));
    await waitFor(() => expect(onClose).toHaveBeenCalled());
  });

  it('keeps the drawer open after a caption edit so the new version can be reviewed', async () => {
    const onDecide = vi.fn().mockResolvedValue(true);
    const onClose = vi.fn();
    render(<ReviewDrawer content={content} onClose={onClose} onDecide={onDecide} />);

    const input = await screen.findByPlaceholderText('Edit caption...');
    fireEvent.change(input, { target: { value: 'a tightened caption' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save Edit' }));

    await waitFor(() => expect(api.contentEdit).toHaveBeenCalledWith('c-1', 'a tightened caption'));
    expect(onClose).not.toHaveBeenCalled();
    await waitFor(() => expect(api.contentPreview).toHaveBeenCalledTimes(2));
  });

  it('falls back to the raw asset when the replica cannot load', async () => {
    api.contentPreview.mockRejectedValue(new Error('preview service down'));
    render(<ReviewDrawer content={content} onClose={() => {}} onDecide={() => true} />);

    expect(await screen.findByText(/replica unavailable/i)).toBeTruthy();
    expect(screen.getByText('preview service down')).toBeTruthy();
    expect(screen.getByRole('img', { name: 'draft preview' })).toBeTruthy();
  });

  it('shows the consistency score against the threshold', async () => {
    render(<ReviewDrawer content={content} onClose={() => {}} onDecide={() => true} />);
    expect(await screen.findByText(/0\.710/)).toBeTruthy();
  });
});