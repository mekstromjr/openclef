import { describe, expect, it } from 'vitest';
import { retryAfter } from './auth';
import { ApiError } from './client';

describe('retryAfter', () => {
  it('reads the seconds beside the code', () => {
    expect(retryAfter(new ApiError(429, 'rate_limited', { detail: 'rate_limited', retry_after_seconds: 42 }))).toBe(42);
  });
  it('reads a server from before the one error shape', () => {
    expect(retryAfter(new ApiError(429, { error: 'rate_limited', retry_after_seconds: 17 }))).toBe(17);
  });
  it('falls back to a minute', () => {
    expect(retryAfter(new ApiError(429, 'rate_limited'))).toBe(60);
  });
});
