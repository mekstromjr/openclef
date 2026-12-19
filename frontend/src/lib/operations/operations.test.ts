import { describe, expect, it } from 'vitest';
import { daysLeft, failedSinceLastGood, formatSize, nextBackup, type BackupRun, type Operations } from './operations';

function run(started_at: string, status: BackupRun['status']): BackupRun {
  return {
    id: started_at,
    started_at,
    finished_at: started_at,
    status,
    reason: 'changes',
    storage_key: null,
    size_bytes: null,
    files: null,
    error: status === 'failed' ? 'boom' : null
  };
}

describe('formatSize', () => {
  it('picks a unit', () => {
    expect(formatSize(10)).toBe('1 KB');
    expect(formatSize(650 * 1024)).toBe('650 KB');
    expect(formatSize(2.5 * 1024 * 1024)).toBe('2.5 MB');
    expect(formatSize(480 * 1024 * 1024)).toBe('480 MB');
    expect(formatSize(1.2 * 1024 ** 3)).toBe('1.2 GB');
  });
});

describe('daysLeft', () => {
  const now = new Date('2026-12-06T12:00:00Z');
  it('rounds up and never goes below zero', () => {
    expect(daysLeft('2026-12-09T12:00:00Z', now)).toBe(3);
    expect(daysLeft('2026-12-06T13:00:00Z', now)).toBe(1);
    expect(daysLeft('2026-12-06T11:00:00Z', now)).toBe(0);
  });
});

describe('failedSinceLastGood', () => {
  const good = run('2026-12-06T10:00:00Z', 'ok');
  it('shows a failure newer than the last good backup', () => {
    const failed = run('2026-12-06T11:00:00Z', 'failed');
    expect(failedSinceLastGood([failed, good], good)).toBe(failed);
    expect(failedSinceLastGood([failed], null)).toBe(failed);
  });
  it('hides an older failure and an ongoing run', () => {
    const old = run('2026-12-06T09:00:00Z', 'failed');
    expect(failedSinceLastGood([good, old], good)).toBeNull();
    expect(failedSinceLastGood([run('2026-12-06T11:00:00Z', 'running'), old], good)).toBeNull();
    expect(failedSinceLastGood([], null)).toBeNull();
  });
});

describe('nextBackup', () => {
  const base: Operations['backups'] = {
    enabled: true,
    interval_hours: 6,
    retention_days: 30,
    changed_since_last: true,
    last_ok: run('2026-12-06T10:00:00Z', 'ok'),
    recent: []
  };
  it('says what happens next', () => {
    expect(nextBackup(base)).toContain('within 6 hours');
    expect(nextBackup({ ...base, interval_hours: 1 })).toContain('within 1 hour.');
    expect(nextBackup({ ...base, changed_since_last: false })).toContain('Nothing has changed');
    expect(nextBackup({ ...base, last_ok: null })).toContain('first backup');
    expect(nextBackup({ ...base, enabled: false })).toContain('turned off');
  });
});
