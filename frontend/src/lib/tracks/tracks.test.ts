import { describe, expect, it } from 'vitest';
import { ApiError } from '$lib/api';
import {
  SPEEDS,
  canPlay,
  clock,
  defaultLabel,
  durationMs,
  pinnedTo,
  speedLabel,
  trackFileUrl,
  trackLength,
  trackUploadError
} from './tracks';

describe('canPlay', () => {
  it('plays audio, not MIDI (yet)', () => {
    for (const format of ['mp3', 'm4a', 'ogg', 'wav', 'flac'] as const) expect(canPlay({ format })).toBe(true);
    expect(canPlay({ format: 'midi' })).toBe(false);
  });
});

describe('trackFileUrl', () => {
  it('plays inline and downloads on request', () => {
    expect(trackFileUrl('t')).toBe('/api/v1/tracks/t/file');
    expect(trackFileUrl('t', true)).toBe('/api/v1/tracks/t/file?download=true');
  });
});

describe('clock', () => {
  it('reads minutes and seconds, hours when there are any', () => {
    expect(clock(0)).toBe('0:00');
    expect(clock(7.9)).toBe('0:07');
    expect(clock(185)).toBe('3:05');
    expect(clock(3723)).toBe('1:02:03');
  });
  it('is empty when not known', () => {
    for (const value of [null, undefined, Number.NaN, Infinity, -1]) expect(clock(value)).toBe('');
  });
  it('reads a stored length', () => {
    expect(trackLength({ duration_ms: 185_400 })).toBe('3:05');
    expect(trackLength({ duration_ms: null })).toBe('');
  });
});

describe('speeds', () => {
  it('run slowest first and include normal speed', () => {
    expect([...SPEEDS]).toEqual([...SPEEDS].sort((a, b) => a - b));
    expect(SPEEDS).toContain(1);
    expect(speedLabel(0.75)).toBe('75%');
    expect(speedLabel(1)).toBe('100%');
  });
});

describe('pinnedTo', () => {
  const parts = [{ id: 'a', label: 'Full Score' }, { id: 'b', label: 'Cello' }];
  it("names the part, or nothing for the whole piece or a part that's gone", () => {
    expect(pinnedTo({ part_id: 'b' }, parts)).toBe('Cello');
    expect(pinnedTo({ part_id: null }, parts)).toBeNull();
    expect(pinnedTo({ part_id: 'gone' }, parts)).toBeNull();
  });
});

describe('defaultLabel', () => {
  it('drops the extension as the server does', () => {
    expect(defaultLabel('Accompaniment.mp3')).toBe('Accompaniment');
    expect(defaultLabel('take.2.wav')).toBe('take.2');
    expect(defaultLabel('.hidden')).toBe('.hidden');
    expect(defaultLabel('noext')).toBe('noext');
  });
});

describe('durationMs', () => {
  it('keeps a real length, drops what the browser could not read', () => {
    expect(durationMs(3.2504)).toBe(3250);
    for (const value of [0, -1, Number.NaN, Infinity]) expect(durationMs(value)).toBeNull();
  });
});

describe('trackUploadError', () => {
  it('explains each refusal', () => {
    expect(trackUploadError(new ApiError(413, 'upload_too_large'))).toBe('This file is larger than the upload limit.');
    expect(trackUploadError(new ApiError(415, 'not_a_track'))).toContain("isn't an audio or MIDI file");
    expect(trackUploadError(new ApiError(422, 'part_not_found'))).toBe('That part was removed. Pick another, or the whole piece.');
    expect(trackUploadError(new ApiError(404, 'arrangement_not_found'))).toBe('This piece was deleted.');
  });
  it('falls back to the general upload messages', () => {
    expect(trackUploadError(new ApiError(0, 'network_error'))).toBe('Network error. Check your connection and try again.');
    expect(trackUploadError(new ApiError(422, 'other'))).toBe('Upload failed (422).');
    expect(trackUploadError(new Error('x'))).toBe('Upload failed.');
  });
});
