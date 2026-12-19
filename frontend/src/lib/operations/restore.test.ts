import { describe, expect, it } from 'vitest';
import { ApiError } from '$lib/api';
import { filesLine, missingUploads, restoreError, type RestoreCheck } from './restore';

const check = (over: Partial<RestoreCheck> = {}): RestoreCheck => ({
  created_at: '2026-12-16T00:00:00Z',
  version: 'v0.40.0',
  schema_revision: 'x',
  files_total: 3,
  files_found: 3,
  missing: [],
  restored: false,
  ...over
});

describe('restoreError', () => {
  it('names each refusal', () => {
    expect(restoreError(new ApiError(409, { code: 'not_empty', message: 'users' }))).toMatch(/already has music/);
    expect(restoreError(new ApiError(422, { code: 'schema_mismatch', message: '' }))).toMatch(
      /different OpenClef version/
    );
    expect(restoreError(new ApiError(413, 'upload_too_large'))).toMatch(/larger than an upload/);
  });

  it('falls back to the status, then to a plain message', () => {
    expect(restoreError(new ApiError(0, 'network_error'))).toMatch(/can’t be reached/);
    expect(restoreError(new ApiError(403, 'forbidden'))).toMatch(/Only an admin/);
    expect(restoreError(new ApiError(500, { code: 'something_new' }))).toBe('The backup couldn’t be checked.');
    expect(restoreError(new Error('x'))).toBe('The backup couldn’t be checked.');
  });
});

describe('filesLine', () => {
  it('says all are here, or how many are missing', () => {
    expect(filesLine(check())).toBe('All 3 stored files the backup lists are here.');
    expect(filesLine(check({ files_total: 1, files_found: 1 }))).toBe('All 1 stored file the backup lists are here.');
    expect(filesLine(check({ files_found: 2 }))).toBe('2 of 3 stored files the backup lists are here. 1 is missing.');
    expect(filesLine(check({ files_found: 1 }))).toBe('1 of 3 stored files the backup lists are here. 2 are missing.');
    expect(filesLine(check({ files_total: 0, files_found: 0 }))).toBe('The backup lists no stored files.');
  });
});

describe('missingUploads', () => {
  it('keeps only the music itself', () => {
    const missing = ['scores/a/b.pdf', 'thumbnails/b.png', 'display/b.pdf'];
    expect(missingUploads(check({ missing }))).toEqual(['scores/a/b.pdf']);
  });
});
