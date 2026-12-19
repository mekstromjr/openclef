// Practice tracks (openclef#95): the rules the piece page, the library and
// the player share. Pure, so they're tested without a browser.
import { ApiError, uploadErrorMessage, type Part, type Track } from '$lib/api';
import type { Listening } from './player.svelte';

/** What the file picker offers. The server decides from the bytes. */
export const TRACK_ACCEPT = 'audio/*,.mp3,.m4a,.aac,.ogg,.oga,.opus,.wav,.flac,.mid,.midi';

/** Speeds offered for practice, slowest first. */
export const SPEEDS = [0.5, 0.6, 0.7, 0.75, 0.8, 0.9, 1, 1.1, 1.25] as const;

/** What the player needs to play `track` of `piece`. MIDI is a list of
 * notes, not sound: the synthesizer plays it, not <audio>. */
export function listening(
  track: Pick<Track, 'id' | 'label' | 'format'>,
  piece: { id: string; title: string }
): Listening {
  return {
    id: track.id,
    label: track.label,
    piece: piece.title,
    arrangementId: piece.id,
    midi: track.format === 'midi'
  };
}

export function trackFileUrl(id: string, download = false): string {
  return `/api/v1/tracks/${id}/file${download ? '?download=true' : ''}`;
}

/** "0:07", "3:05", "1:02:03"; empty when not known. */
export function clock(seconds: number | null | undefined): string {
  if (seconds == null || !Number.isFinite(seconds) || seconds < 0) return '';
  const whole = Math.floor(seconds);
  const h = Math.floor(whole / 3600);
  const m = Math.floor((whole % 3600) / 60);
  const s = String(whole % 60).padStart(2, '0');
  return h ? `${h}:${String(m).padStart(2, '0')}:${s}` : `${m}:${s}`;
}

export function trackLength(track: Pick<Track, 'duration_ms'>): string {
  return track.duration_ms == null ? '' : clock(track.duration_ms / 1000);
}

/** "75%", "100%". */
export function speedLabel(rate: number): string {
  return `${Math.round(rate * 100)}%`;
}

/** The part a track is pinned to, by its label; null for the whole piece
 * (or a part that isn't listed any more). */
export function pinnedTo(track: Pick<Track, 'part_id'>, parts: Pick<Part, 'id' | 'label'>[]): string | null {
  if (!track.part_id) return null;
  return parts.find((part) => part.id === track.part_id)?.label ?? null;
}

/** "Accompaniment.mp3" -> "Accompaniment", as the server names an
 * unlabelled track. */
export function defaultLabel(filename: string): string {
  const dot = filename.lastIndexOf('.');
  return (dot > 0 ? filename.slice(0, dot) : filename).trim();
}

/** A browser's reading of a duration in seconds, as whole milliseconds; null
 * when it couldn't tell (MIDI, a stream, a file it can't decode). */
export function durationMs(seconds: number): number | null {
  if (!Number.isFinite(seconds) || seconds <= 0) return null;
  return Math.round(seconds * 1000);
}

/** Human-readable message for a failed track upload. */
export function trackUploadError(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 413) return 'This file is larger than the upload limit.';
    if (error.status === 415) {
      return "This isn't an audio or MIDI file OpenClef can use. Try MP3, M4A, Ogg, WAV, FLAC or MIDI.";
    }
    if (error.status === 422 && error.detail === 'part_not_found') {
      return 'That part was removed. Pick another, or the whole piece.';
    }
    if (error.status === 404) return 'This piece was deleted.';
  }
  return uploadErrorMessage(error);
}

/** The viewer's Tracks tab order: tracks for the part on screen first, then
 * those for the whole piece, then other parts'. Upload order within each. */
export function forPart<T extends Pick<Track, 'part_id'>>(tracks: T[], partId: string | null): T[] {
  const rank = (track: T) => (partId && track.part_id === partId ? 0 : track.part_id ? 2 : 1);
  return tracks
    .map((track, index) => ({ track, index }))
    .sort((x, y) => rank(x.track) - rank(y.track) || x.index - y.index)
    .map(({ track }) => track);
}
