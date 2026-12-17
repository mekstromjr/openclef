// The "Deleted. Undo" notice (openclef#45). It lives at layout level, so it
// outlives the page that deleted (deleting a piece leaves its page).
import { ApiError, api } from '$lib/api';
import { deletedMessage, restoreError, restoreUrl, type Kind } from './recently-deleted';

/** How long the notice offers Undo. Recently deleted keeps it for days. */
export const UNDO_MS = 10_000;

type Offer = {
  text: string;
  error: string | null;
  busy: boolean;
  undo: () => Promise<void>;
};

export const undoNotice = $state<{ offer: Offer | null }>({ offer: null });

let timer: ReturnType<typeof setTimeout> | undefined;

export function dismissUndo(): void {
  clearTimeout(timer);
  undoNotice.offer = null;
}

/** Offer Undo for something just deleted. `restored` runs after a
 * successful undo (go back to it, or reload the page showing it). */
export function offerUndo(kind: Kind, id: string, name: string, restored: () => void | Promise<void>): void {
  clearTimeout(timer);
  const offer: Offer = {
    text: deletedMessage(kind, name),
    error: null,
    busy: false,
    undo: async () => {
      clearTimeout(timer);
      offer.busy = true;
      try {
        await api.post(restoreUrl(kind, id));
        dismissUndo();
        await restored();
      } catch (e) {
        offer.busy = false;
        offer.error = restoreError(e instanceof ApiError && typeof e.detail === 'string' ? e.detail : undefined, name);
      }
    }
  };
  undoNotice.offer = offer;
  timer = setTimeout(dismissUndo, UNDO_MS);
}
