import { describe, it, expect, vi, beforeEach } from 'vitest';
import { fireEvent, render, screen } from '@testing-library/react';
import Management from '../src/Management.jsx';
import { api, management } from '../src/api.js';

vi.mock('../src/api.js', () => ({
  assetUrl: (p) => p || '',
  api: {
    authStatus: vi.fn(async () => ({ required: false })),
    personas: vi.fn(async () => []),
    killSwitch: vi.fn(async () => ({})),
    generate: vi.fn(async () => ({})),
  },
  management: {
    personaDetail: vi.fn(async () => ({})),
    createPersona: vi.fn(async () => ({})),
    updateIdentityKit: vi.fn(async () => ({})),
    setAccount: vi.fn(async () => ({})),
    unlinkAccount: vi.fn(async () => ({})),
    beginVerification: vi.fn(async () => ({})),
    verifyCode: vi.fn(async () => ({})),
    revokeAccount: vi.fn(async () => ({})),
    guidance: vi.fn(async () => ({})),
    applyGuidance: vi.fn(async () => ({})),
    lineage: vi.fn(async () => []),
  },
}));

describe('Management persona form', () => {
  const notify = vi.fn();

  beforeEach(() => {
    vi.clearAllMocks();
  });

  it('surfaces a validation error instead of calling the API', async () => {
    render(<Management surface="Persona detail" personas={[]} notify={notify} />);

    fireEvent.click(screen.getByRole('button', { name: 'Create persona' }));

    expect(await screen.findByRole('alert')).toHaveTextContent('Display name is required.');
    expect(management.createPersona).not.toHaveBeenCalled();
  });
});
