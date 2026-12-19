import { beforeEach, describe, expect, it, vi } from 'vitest';
import type { User } from '$lib/api';

const user = { id: 'u1', username: 'owner', role: 'admin' } as User;

vi.mock('$lib/api', async (original) => ({
  ...(await original<typeof import('$lib/api')>()),
  api: { get: vi.fn(), post: vi.fn(async () => user) }
}));
vi.mock('$lib/offline/store.svelte', () => ({
  claimOffline: vi.fn(async () => {}),
  clearOffline: vi.fn(async () => {}),
  fallbackTimeout: () => ({}),
  offlineUser: () => user
}));
vi.mock('$lib/viewer/score-theme.svelte', () => ({ forgetTheme: vi.fn(), loadTheme: vi.fn(async () => {}) }));
vi.mock('$lib/tracks/player.svelte', () => ({ stopListening: vi.fn() }));

const { authState, login, setup } = await import('./auth.svelte');
const store = await import('$lib/offline/store.svelte');
const theme = await import('$lib/viewer/score-theme.svelte');

describe('signing in', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    // As after an offline start: the device's saved account, no server.
    Object.assign(authState, { user, setupComplete: true, loading: false, offline: true });
  });

  it('by password ends offline mode, so notes sync with the server again (#101)', async () => {
    await login('owner', 'secret');
    expect(authState.offline).toBe(false);
    expect(authState.user).toEqual(user);
    expect(store.claimOffline).toHaveBeenCalledWith(user);
    expect(theme.loadTheme).toHaveBeenCalled();
  });

  it('by first-run setup does everything a password sign-in does', async () => {
    await setup('owner', 'secret');
    expect(authState.offline).toBe(false);
    expect(authState.setupComplete).toBe(true);
    expect(store.claimOffline).toHaveBeenCalledWith(user);
    expect(theme.loadTheme).toHaveBeenCalled();
  });
});
