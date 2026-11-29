/**
 * Reactive auth state shared across the SPA.
 *
 * Svelte 5 $state-based store. The single `authState` object is the
 * source of truth; components read from it directly. `bootstrap()`
 * runs once on app load and sets `user` to the result of /auth/me
 * (or null on 401), plus `setupComplete` from /setup/status.
 *
 * Route guards (in +layout.svelte) consume these to decide redirects.
 */
import { ApiError, api, type SetupStatus, type User } from '$lib/api';
import { isUnreachable } from '$lib/offline/prepared';
import { claimOffline, clearOffline, offlineUser } from '$lib/offline/store.svelte';

export type AuthState = {
  user: User | null;
  setupComplete: boolean | null; // null = not yet checked
  loading: boolean;
  /** The server couldn't be reached; signed in as whoever saved setlists here. */
  offline: boolean;
};

export const authState = $state<AuthState>({
  user: null,
  setupComplete: null,
  loading: true,
  offline: false
});

/** Start up without the server, as the account that saved setlists on
 * this device (openclef#57). False when nothing is saved here. */
function startOffline(): boolean {
  const user = offlineUser();
  if (!user) return false;
  authState.user = user;
  authState.setupComplete = true;
  authState.offline = true;
  return true;
}

export async function bootstrap(): Promise<void> {
  authState.loading = true;
  authState.offline = false;
  try {
    try {
      const status = await api.get<SetupStatus>('/api/v1/setup/status');
      authState.setupComplete = status.users_exist;
    } catch (e) {
      if (isUnreachable(e) && startOffline()) return;
      authState.setupComplete = null;
    }

    if (authState.setupComplete) {
      try {
        authState.user = await api.get<User>('/api/v1/auth/me');
        await claimOffline(authState.user);
      } catch (e) {
        if (e instanceof ApiError && e.status === 401) {
          authState.user = null;
        } else if (isUnreachable(e) && startOffline()) {
          return;
        } else {
          throw e;
        }
      }
    } else {
      authState.user = null;
    }
  } finally {
    authState.loading = false;
  }
}

export async function login(username: string, password: string): Promise<void> {
  authState.user = await api.post<User>('/api/v1/auth/login', { username, password });
  await claimOffline(authState.user);
  authState.setupComplete = true;
}

export async function logout(): Promise<void> {
  try {
    await api.post<void>('/api/v1/auth/logout');
  } catch (e) {
    // Offline, signing out still forgets everything on this device.
    if (!isUnreachable(e)) throw e;
  }
  // A shared device must not keep one person's saved music for the next.
  await clearOffline();
  authState.user = null;
}

export async function setup(
  username: string,
  password: string,
  email?: string
): Promise<void> {
  authState.user = await api.post<User>('/api/v1/setup', {
    username,
    password,
    email: email || null
  });
  authState.setupComplete = true;
}
