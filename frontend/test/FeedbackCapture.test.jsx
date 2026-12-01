import { describe, it, expect, vi, beforeEach } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import FeedbackCapture from '../src/FeedbackCapture.jsx';
import { api } from '../src/api.js';

vi.mock('../src/api.js', () => ({
  assetUrl: (p) => (p ? `/assets/${String(p).replace(/\\/g, '/').replace(/^\/?assets\//, '')}` : ''),
  api: {
    personas: vi.fn(),
    feedbackPosts: vi.fn(),
    feedbackSummary: vi.fn(),
    feedback: vi.fn(),
  },
}));

const personas = [
  { slug: 'ananya', display_name: 'Ananya Iyer', account_handle: '@ananya.iyer' },
  { slug: 'meera', display_name: 'Meera', account_handle: '@meera' },
];

const board = (over = {}) => ({
  persona: {
    slug: 'ananya', handle: '@ananya.iyer', name: 'Ananya Iyer', avatar: '',
    disclosure_line: 'AI-generated character',
  },
  posts: [
    {
      id: 'c-1', kind: 'image',
      media: { url: '/assets/p.png', filename: 'p.png' },
      caption: 'landing light\n\nAI-generated character',
      permalink: 'https://www.instagram.com/p/abc/',
      published_at: '2026-11-29T10:00:00+00:00',
      reading: null, reading_count: 0,
    },
  ],
  unread_posts: ['c-1'],
  ...over,
});

const summary = (over = {}) => ({
  persona_id: 'p-1', posts_read: 0, median_likes: null, average_rate: null,
  items: [], learnings: '', ...over,
});

beforeEach(() => {
  api.personas.mockResolvedValue(personas);
  api.feedbackPosts.mockResolvedValue(board());
  api.feedbackSummary.mockResolvedValue(summary());
  api.feedback.mockResolvedValue({ id: 'f-1' });
});

describe('Feedback loop page', () => {
  it('lists the personas and loads the first one', async () => {
    render(<FeedbackCapture />);
    await screen.findByText(/Feedback loop/i);
    await waitFor(() => expect(api.feedbackPosts).toHaveBeenCalledWith('ananya'));
    expect(screen.getByRole('combobox').value).toBe('ananya');
  });

  it('says a live post is waiting for a reading instead of showing numbers', async () => {
    render(<FeedbackCapture />);
    expect(await screen.findByText(/1 waiting/)).toBeTruthy();
    expect(screen.getByText(/no reading recorded yet/i)).toBeTruthy();
    expect(screen.queryByText(/\d+ likes/)).toBeNull();
  });

  it('records a reading with the numbers the operator typed', async () => {
    render(<FeedbackCapture />);
    fireEvent.click(await screen.findByRole('button', { name: 'Record reading' }));

    fireEvent.change(screen.getByLabelText('likes on this post'), { target: { value: '412' } });
    fireEvent.change(screen.getByLabelText('reach on this post'), { target: { value: '5100' } });
    fireEvent.change(screen.getByLabelText('what you noticed'), {
      target: { value: 'the landing light carried it' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Save reading' }));

    await waitFor(() => expect(api.feedback).toHaveBeenCalledWith({
      content_item_id: 'c-1', likes: 412, saves: 0, comments: 0, reach: 5100,
      note: 'the landing light carried it',
    }));
  });

  it('treats blank or junk numbers as zero rather than NaN', async () => {
    render(<FeedbackCapture />);
    fireEvent.click(await screen.findByRole('button', { name: 'Record reading' }));
    fireEvent.change(screen.getByLabelText('likes on this post'), { target: { value: 'abc' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save reading' }));

    await waitFor(() => expect(api.feedback).toHaveBeenCalledWith(
      expect.objectContaining({ likes: 0, reach: 0 }),
    ));
  });

  it('shows the exact block the next brief will receive', async () => {
    api.feedbackSummary.mockResolvedValue(summary({
      posts_read: 3, median_likes: 90, average_rate: 4.1,
      learnings: 'What has worked on her own recent posts (taste only ...)\n- landed well: "landing light"',
    }));
    render(<FeedbackCapture />);
    const block = await screen.findByText(/What has worked on her own recent posts/);
    expect(block.tagName).toBe('PRE');
  });

  it('explains that nothing is learned until a reading exists', async () => {
    render(<FeedbackCapture />);
    expect(await screen.findByText(/nothing is learned|no performance guidance/i)).toBeTruthy();
  });

  it('says so plainly when there is nothing published yet', async () => {
    api.feedbackPosts.mockResolvedValue(board({ posts: [], unread_posts: [] }));
    render(<FeedbackCapture />);
    expect(await screen.findByText(/No published posts yet/i)).toBeTruthy();
  });

  it('never offers a control that posts to Instagram', async () => {
    const { container } = render(<FeedbackCapture />);
    await screen.findByText(/Feedback loop/i);
    const labels = [...container.querySelectorAll('button, a')].map((n) => n.textContent.trim());
    expect(labels.join(' ')).not.toMatch(/publish|schedule|open instagram|auto/i);
  });
});