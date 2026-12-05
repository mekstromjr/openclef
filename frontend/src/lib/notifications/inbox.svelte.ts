/**
 * The bell's state (openclef#83): the unread count, polled about once a
 * minute while the tab is visible and on coming back to it, and the list,
 * loaded when the bell opens. The same polls ask SvelteKit whether a newer
 * release has been deployed, for the "OpenClef was updated" entry: an open
 * tab otherwise keeps running the release it started with.
 */
import { updated } from '$app/state';
import { api } from '$lib/api';
import type { Notification } from './describe';

const POLL_MS = 60_000;

class Inbox {
  unread = $state(0);
  items = $state<Notification[]>([]);
  total = $state(0);
  loading = $state(false);
  failed = $state(false);
  #timer: ReturnType<typeof setInterval> | undefined;

  /** Something new to look at: unread notifications or a new release. */
  get dot(): boolean {
    return this.unread > 0 || updated.current;
  }

  async refresh() {
    if (typeof document !== 'undefined' && document.visibilityState !== 'visible') return;
    try {
      this.unread = (await api.get<{ unread: number }>('/api/v1/notifications/unread')).unread;
    } catch {
      // Offline or signed out: keep what we had.
    }
    try {
      // A tab that stays open never reloads, so the browser wouldn't look
      // for a newer service worker either; ask it to, then ask SvelteKit
      // whether the server runs a newer release.
      await navigator.serviceWorker?.getRegistration().then((registration) => registration?.update());
    } catch {
      // No service worker here, or no network.
    }
    try {
      await updated.check();
    } catch {
      // No network: ask again next time.
    }
  }

  start() {
    this.stop();
    void this.refresh();
    this.#timer = setInterval(() => void this.refresh(), POLL_MS);
  }

  stop() {
    clearInterval(this.#timer);
    this.#timer = undefined;
  }

  /** Load the list, then mark what it shows as read. */
  async open() {
    this.loading = true;
    this.failed = false;
    try {
      const body = await api.get<{ items: Notification[]; unread: number; total: number }>('/api/v1/notifications');
      this.items = body.items;
      this.total = body.total;
      this.unread = body.unread;
      const fresh = body.items.filter((item) => !item.read).map((item) => item.id);
      if (fresh.length) {
        this.unread = (await api.post<{ unread: number }>('/api/v1/notifications/read', { ids: fresh })).unread;
      }
    } catch {
      this.failed = true;
    } finally {
      this.loading = false;
    }
  }

  async dismiss(id: string) {
    const before = this.items;
    this.items = this.items.filter((item) => item.id !== id);
    this.total = Math.max(0, this.total - 1);
    try {
      await api.delete(`/api/v1/notifications/${id}`);
    } catch {
      this.items = before;
      this.total += 1;
    }
  }

  /** Clear everything up to the newest one shown. */
  async clearAll() {
    const newest = this.items[0]?.created_at;
    const query = newest ? `?${new URLSearchParams({ up_to: newest })}` : '';
    try {
      await api.delete(`/api/v1/notifications${query}`);
      this.items = [];
      this.total = 0;
      this.unread = 0;
      await this.refresh();
    } catch {
      this.failed = true;
    }
  }

  forget() {
    this.stop();
    this.unread = 0;
    this.items = [];
    this.total = 0;
  }
}

export const inbox = new Inbox();
