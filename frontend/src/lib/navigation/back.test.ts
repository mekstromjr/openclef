import { describe, expect, it } from 'vitest';
import { backLabel } from './back';

const at = (path: string) => new URL(path, 'https://openclef.example');

describe('backLabel', () => {
  it('names where you came from', () => {
    expect(backLabel(at('/?tag=Hymns'))).toBe('Library');
    expect(backLabel(at('/setlists/abc'))).toBe('Setlist');
    expect(backLabel(at('/setlists/abc/play?at=2'))).toBe('Player');
    expect(backLabel(at('/setlists'))).toBe('Setlists');
    expect(backLabel(at('/arrangements/x'))).toBe('Previous piece');
    expect(backLabel(at('/settings'))).toBe('Settings');
    expect(backLabel(at('/docs/guides'))).toBe('Back');
  });

  it('falls back to the library when opened directly', () => {
    expect(backLabel(null)).toBe('Library');
  });
});
