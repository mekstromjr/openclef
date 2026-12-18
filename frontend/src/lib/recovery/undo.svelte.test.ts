import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

const post = vi.fn();
vi.mock('$lib/api', () => {
  class ApiError extends Error {
    status: number;
    detail: unknown;
    constructor(status: number, detail: unknown) {
      super(String(detail));
      this.status = status;
      this.detail = detail;
    }
  }
  return { ApiError, api: { post: (...args: unknown[]) => post(...args) } };
});

const { ApiError } = await import('$lib/api');
const { UNDO_MS, dismissUndo, offerUndo, undoNotice } = await import('./undo.svelte');

describe('the Undo notice', () => {
  beforeEach(() => {
    vi.useFakeTimers();
    post.mockReset();
  });
  afterEach(() => {
    dismissUndo();
    vi.useRealTimers();
  });

  it('offers Undo for a while, then goes', () => {
    offerUndo('part', 'p1', 'Cello', () => {});
    expect(undoNotice.offer?.text).toBe('Deleted the Cello part.');
    vi.advanceTimersByTime(UNDO_MS - 1);
    expect(undoNotice.offer).not.toBeNull();
    vi.advanceTimersByTime(1);
    expect(undoNotice.offer).toBeNull();
  });

  it('restores, closes, then runs what comes after', async () => {
    post.mockResolvedValue({});
    const restored = vi.fn();
    offerUndo('setlist', 's1', 'Sunday', restored);
    await undoNotice.offer!.undo();
    expect(post).toHaveBeenCalledWith('/api/v1/recently-deleted/setlists/s1/restore');
    expect(undoNotice.offer).toBeNull();
    expect(restored).toHaveBeenCalledOnce();
  });

  it('shows why an undo failed, and stays', async () => {
    post.mockRejectedValue(new ApiError(404, 'deleted_part_not_found'));
    const restored = vi.fn();
    offerUndo('part', 'p1', 'Cello', restored);
    await undoNotice.offer!.undo();
    expect(undoNotice.offer?.error).toBe("Cello can't be restored any more: it was restored already, or erased.");
    expect(undoNotice.offer?.busy).toBe(false);
    expect(restored).not.toHaveBeenCalled();
    vi.advanceTimersByTime(UNDO_MS * 2);
    expect(undoNotice.offer).not.toBeNull();
  });

  it('is busy while asking, so a second click does nothing', async () => {
    let finish: (value: unknown) => void = () => {};
    post.mockReturnValue(new Promise((resolve) => (finish = resolve)));
    offerUndo('piece', 'a1', 'Elegy', () => {});
    const first = undoNotice.offer!.undo();
    expect(undoNotice.offer?.busy).toBe(true);
    await undoNotice.offer!.undo();
    expect(post).toHaveBeenCalledOnce();
    finish({});
    await first;
  });

  it('a newer delete replaces the offer', () => {
    offerUndo('part', 'p1', 'Cello', () => {});
    offerUndo('part', 'p2', 'Viola', () => {});
    expect(undoNotice.offer?.text).toBe('Deleted the Viola part.');
  });
});
