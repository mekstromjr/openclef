import { describe, expect, it } from 'vitest';
import { loginPath, safeNext } from './next';

const origin = 'https://openclef.example';
const at = (path: string) => new URL(path, origin);

describe('loginPath', () => {
  it('remembers the page that needed signing in', () => {
    expect(loginPath(at('/setlists/abc/play?at=3'))).toBe('/login?next=%2Fsetlists%2Fabc%2Fplay%3Fat%3D3');
    expect(loginPath(at('/?q=fauré'))).toBe(`/login?next=${encodeURIComponent('/?q=faur%C3%A9')}`);
  });
  it('needs no next for the library, or for sign-in itself', () => {
    expect(loginPath(at('/'))).toBe('/login');
    expect(loginPath(at('/login?next=%2Fsettings'))).toBe('/login');
  });
});

describe('safeNext', () => {
  it('goes back to a page on this site, with its query and fragment', () => {
    expect(safeNext('/setlists/abc/play?at=3#2', origin)).toBe('/setlists/abc/play?at=3#2');
  });
  it('never leaves the site', () => {
    for (const bad of ['//evil.example', '/\\evil.example', 'https://evil.example/x', 'javascript:alert(1)']) {
      expect(safeNext(bad, origin), bad).toBe('/');
    }
  });
  it('falls back to the library for nothing, or for sign-in pages', () => {
    expect(safeNext(null, origin)).toBe('/');
    expect(safeNext('', origin)).toBe('/');
    expect(safeNext('/login', origin)).toBe('/');
    expect(safeNext('/setup', origin)).toBe('/');
  });
});
