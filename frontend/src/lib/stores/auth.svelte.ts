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
import { OFFLINE_TIMEOUT_MS, isUnreachable } from '$lib/offline/prepared';
import { forgetTheme, loadTheme } from '$lib/viewer/score-theme.svelte';
import { claimOffline, clearOffline, fallbackTimeout, offlineUser } from '$lib/offline/store.svelte';
import { stopListening } from '$lib/tracks/player.svelte';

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

// Set when signing out offline: the server never heard it, so its session
// is still alive. The next start-up with a network finishes the sign-out.
const PENDING_SIGN_OUT = 'openclef.pending-sign-out';

function pendingSignOut(): boolean {
  try {
    return localStorage.getItem(PENDING_SIGN_OUT) !== null;
  } catch {
    return false;
  }
}

function setPendingSignOut(pending: boolean) {
  try {
    if (pending) localStorage.setItem(PENDING_SIGN_OUT, '1');
    else localStorage.removeItem(PENDING_SIGN_OUT);
  } catch {
    // Blocked storage: nothing to remember it in.
  }
}

/** Finish an offline sign-out, if one is pending. False while the server
 * is still unreachable. Run before any sign-in, so it can't end the new
 * session instead of the old one. */
export async function finishSignOut(): Promise<boolean> {
  if (!pendingSignOut()) return true;
  try {
    // Timed out like any call with a fallback: a network that accepts the
    // connection but never answers would hold up start-up.
    await api.post<void>('/api/v1/auth/logout', undefined, { timeoutMs: OFFLINE_TIMEOUT_MS });
  } catch (e) {
    if (isUnreachable(e)) return false;
    // Any answer (even 401, already signed out) means the server heard it.
  }
  setPendingSignOut(false);
  return true;
}

export async function bootstrap(): Promise<void> {
  authState.loading = true;
  authState.offline = false;
  try {
    if (!(await finishSignOut())) {
      // Still offline, and signed out on this device: nobody is signed in.
      authState.user = null;
      authState.setupComplete = true;
      return;
    }
    try {
      const status = await api.get<SetupStatus>('/api/v1/setup/status', fallbackTimeout());
      authState.setupComplete = status.users_exist;
    } catch (e) {
      if (isUnreachable(e) && startOffline()) return;
      authState.setupComplete = null;
    }

    if (authState.setupComplete) {
      try {
        authState.user = await api.get<User>('/api/v1/auth/me', fallbackTimeout());
        await claimOffline(authState.user);
        // Dark scores or not (openclef#41): the account's choice.
        void loadTheme();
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

/** Everything that follows a sign-in, by password or by first-run setup.
 * The server just answered, so this device is online now: an earlier
 * offline start must not keep notes reading from the device (#101). */
async function signedIn(user: User): Promise<void> {
  authState.user = user;
  authState.offline = false;
  authState.setupComplete = true;
  await claimOffline(user);
  // Dark scores or not (openclef#41): the account's choice.
  void loadTheme();
}

export async function login(username: string, password: string): Promise<void> {
  await finishSignOut();
  await signedIn(await api.post<User>('/api/v1/auth/login', { username, password }));
}

export async function logout(): Promise<void> {
  try {
    // A network that accepts the connection but never answers counts as
    // offline, rather than leaving Log out hanging.
    await api.post<void>('/api/v1/auth/logout', undefined, { timeoutMs: OFFLINE_TIMEOUT_MS });
  } catch (e) {
    if (!isUnreachable(e)) throw e;
    // Offline: forget everything on this device now, and tell the server
    // as soon as it can be reached.
    setPendingSignOut(true);
  }
  // A shared device must not keep one person's saved music for the next,
  // nor their track playing.
  stopListening();
  await clearOffline();
  forgetTheme();
  authState.user = null;
}

export async function setup(
  username: string,
  password: string,
  email?: string
): Promise<void> {
  await signedIn(
    await api.post<User>('/api/v1/setup', {
      username,
      password,
      email: email || null
    })
  );
}
