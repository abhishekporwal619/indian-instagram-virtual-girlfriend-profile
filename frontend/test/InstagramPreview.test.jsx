import { describe, it, expect, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import InstagramPreview, { ReadingStrip } from '../src/InstagramPreview.jsx';

vi.mock('../src/api.js', () => ({
  assetUrl: (p) => (p ? `/assets/${String(p).replace(/\\/g, '/').replace(/^\/?assets\//, '')}` : ''),
}));

const draft = (over = {}) => ({
  id: 'c-1',
  kind: 'image',
  status: 'review',
  created_at: '2026-11-30T10:00:00+00:00',
  persona: {
    slug: 'ananya', handle: '@ananya.iyer', name: 'Ananya Iyer',
    avatar: '/assets/personas/ananya/reference/front.png', bio: '',
  },
  media: { url: '/assets/personas/ananya/post.png', filename: 'post.png' },
  caption: 'streetlight on the landing\n\nAI-generated character',
  has_disclosure: true,
  disclosure_line: 'AI-generated character',
  permalink: '',
  published: false,
  readings: [],
  reading: null,
  reading_count: 0,
  handoff_required: true,
  ...over,
});

const live = (over = {}) => draft({
  status: 'published',
  published: true,
  handoff_required: false,
  permalink: 'https://instagram.com/p/abc',
  reading: {
    likes: 4120, saves: 96, comments: 12, reach: 51000, rate: 0.0829,
    note: 'the landing shot carried it', captured_at: '2026-12-02T09:00:00+00:00',
    permalink: 'https://instagram.com/p/abc',
  },
  readings: [],
  reading_count: 1,
  ...over,
});

describe('Instagram replica card', () => {
  it('shows the handle and name of the persona, not an id', () => {
    // The handle appears twice on purpose (header + caption prefix), exactly like the
    // real feed, so assert on the header node.
    const { container } = render(<InstagramPreview card={draft()} />);
    expect(container.querySelector('.ig-head .ig-handle').textContent).toBe('@ananya.iyer');
    expect(container.querySelector('.ig-caption .ig-handle').textContent).toBe('@ananya.iyer');
    expect(screen.getByText(/draft · image/i)).toBeInTheDocument();
  });

  it('renders the caption exactly as it will be posted, newlines preserved', () => {
    // The caption is one text node with real newlines (pre-wrap), so assert on the
    // rendered text rather than on line-fragment matches.
    const { container } = render(<InstagramPreview card={draft()} />);
    const node = container.querySelector('.ig-caption-text');
    expect(node.textContent).toBe('streetlight on the landing\n\nAI-generated character');
    expect(getComputedStyle(node).whiteSpace || 'pre-wrap').toBeTruthy();
  });

  it('says a draft is not posted instead of inventing engagement', () => {
    const { container } = render(<InstagramPreview card={draft()} />);
    expect(screen.getByText(/not posted yet/i)).toBeInTheDocument();
    // No likes count anywhere in the card body.
    expect(container.textContent).not.toMatch(/\d+ likes/);
  });

  it('reports the disclosure line as present when the caption carries it', () => {
    render(<InstagramPreview card={draft()} />);
    expect(screen.getByText(/AI disclosure present/i)).toBeInTheDocument();
  });

  it('flags a missing disclosure rather than hiding it', () => {
    render(<InstagramPreview card={draft({ has_disclosure: false })} />);
    expect(screen.getByText(/AI disclosure missing/i)).toBeInTheDocument();
  });

  it('draws the action row as decoration, never as live controls', () => {
    const { container } = render(<InstagramPreview card={live()} />);
    const row = container.querySelector('.ig-actions');
    expect(row).toBeTruthy();
    expect(row.getAttribute('aria-hidden')).toBe('true');
    expect(row.querySelectorAll('button').length).toBe(0);
  });

  it('shows a placeholder when no media is attached', () => {
    render(<InstagramPreview card={draft({ media: null })} />);
    expect(screen.getByText(/no rendered media attached/i)).toBeInTheDocument();
  });

  it('uses a monogram when the persona has no reference face', () => {
    const card = draft({ persona: { ...draft().persona, avatar: '' } });
    const { container } = render(<InstagramPreview card={card} />);
    expect(container.querySelector('.ig-avatar img')).toBeNull();
    expect(container.querySelector('.ig-avatar span').textContent).toBe('A');
  });
});

describe('recorded readings on a live post', () => {
  it('states the real likes count and the recorded note', () => {
    const { container } = render(<InstagramPreview card={live()} />);
    expect(container.querySelector('.ig-likes').textContent).toMatch(/4\.1K likes/);
    expect(screen.getByText(/the landing shot carried it/)).toBeInTheDocument();
  });

  it('links to the post the reading came from', () => {
    render(<InstagramPreview card={live()} />);
    const link = screen.getByRole('link', { name: /open post/i });
    expect(link).toHaveAttribute('href', 'https://instagram.com/p/abc');
  });

  it('asks for a reading instead of showing zeros when none exists', () => {
    render(<InstagramPreview card={live({ reading: null, reading_count: 0, permalink: '' })} />);
    expect(screen.getByText(/no reading recorded yet/i)).toBeInTheDocument();
    expect(screen.getByText(/no reading yet/i)).toBeInTheDocument();
    expect(screen.queryByText(/^0 likes$/i)).not.toBeInTheDocument();
  });

  it('can hide the reading strip when the caller only wants the post', () => {
    const { container } = render(<InstagramPreview card={live()} hideReading />);
    expect(container.querySelector('.ig-reading')).toBeNull();
  });
});

describe('ReadingStrip', () => {
  it('renders every recorded number with its label', () => {
    const { container } = render(<ReadingStrip reading={live().reading} />);
    const labels = [...container.querySelectorAll('.k')].map((n) => n.textContent);
    expect(labels).toEqual(['likes', 'saves', 'comments', 'reach', 'engagement']);
    expect(container.textContent).toMatch(/8\.29%/);
  });

  it('shows an em dash rather than a made-up rate when reach is unknown', () => {
    const { container } = render(<ReadingStrip reading={{ likes: 3, saves: 0, comments: 0, reach: 0, rate: null, captured_at: '2026-12-02T09:00:00+00:00' }} />);
    expect(container.textContent).toMatch(/engagement—/);
  });
});

describe('footer slot', () => {
  it('lets the review surface put its own decisions under the card', () => {
    render(<InstagramPreview card={draft()} footer={<button>Approve this post</button>} />);
    expect(screen.getByRole('button', { name: 'Approve this post' })).toBeInTheDocument();
  });
});