/**
 * Keep the screen on while a score is performed (openclef#57). The browser
 * drops the lock whenever the page is hidden, so it is asked for again each
 * time the page comes back. Where Wake Lock isn't supported the screen may
 * sleep, and the menu says so.
 */
export type WakeState = 'on' | 'off' | 'unsupported';

/** Hold the lock until the returned function is called. */
export function keepAwake(onChange: (state: WakeState) => void): () => void {
  if (!('wakeLock' in navigator)) {
    onChange('unsupported');
    return () => {};
  }
  let sentinel: WakeLockSentinel | null = null;
  let stopped = false;

  async function acquire() {
    if (stopped || document.visibilityState !== 'visible' || (sentinel && !sentinel.released)) return;
    try {
      const lock = await navigator.wakeLock.request('screen');
      if (stopped) return void lock.release();
      sentinel = lock;
      onChange('on');
      lock.addEventListener('release', () => !stopped && onChange('off'));
    } catch {
      // Refused (low battery, a policy): carry on without it.
      onChange('off');
    }
  }

  const onVisibility = () => void acquire();
  document.addEventListener('visibilitychange', onVisibility);
  void acquire();
  return () => {
    stopped = true;
    document.removeEventListener('visibilitychange', onVisibility);
    void sentinel?.release();
  };
}
