import { describe, expect, it } from 'vitest';
import { inShell, serverDown, shellRoute } from './shell';

const origin = 'https://openclef.example';
const assets = new Set(['/_app/immutable/entry/start.js', '/favicon.png', '/_app/version.json']);
const route = (path: string, mode: RequestMode = 'cors', method = 'GET', at = origin) =>
  shellRoute(new URL(path, at), origin, mode, method, assets);

describe('shellRoute', () => {
  it('answers built assets from the cache', () => {
    expect(route('/_app/immutable/entry/start.js', 'cors')).toBe('asset');
    expect(route('/favicon.png', 'no-cors')).toBe('asset');
  });
  it('answers page loads with the SPA shell', () => {
    expect(route('/setlists/abc/play?at=2', 'navigate')).toBe('page');
    expect(route('/', 'navigate')).toBe('page');
  });
  it('never touches the API, even a navigation to it', () => {
    expect(route('/api/v1/parts/p/file', 'cors')).toBe('network');
    expect(route('/api/v1/auth/oidc/callback?code=x', 'navigate')).toBe('network');
    expect(route('/api/v1/auth/logout', 'navigate', 'POST')).toBe('network');
    expect(route('/health', 'navigate')).toBe('network');
  });
  it('always asks the server which release it runs, even though the build lists it', () => {
    expect(route('/_app/version.json', 'cors')).toBe('network');
  });
  it('leaves other origins, other methods and unknown files alone', () => {
    expect(route('/_app/immutable/entry/start.js', 'cors', 'GET', 'https://elsewhere.example')).toBe('network');
    expect(route('/setlists', 'navigate', 'POST')).toBe('network');
    expect(route('/robots.txt', 'cors')).toBe('network');
  });
});

describe('inShell', () => {
  it('keeps the MIDI synthesizer and sounds out of the shell', () => {
    expect(inShell('/midi/4.4.13-e2ed326ff44d/GeneralUserGS.sf3')).toBe(false);
    expect(inShell('/midi/4.4.13-e2ed326ff44d/spessasynth_processor.min.js')).toBe(false);
  });

  it('keeps everything else', () => {
    expect(inShell('/pdfjs/6.4.299/wasm/openjpeg.wasm')).toBe(true);
    expect(inShell('/favicon.svg')).toBe(true);
    expect(inShell('/_app/immutable/entry/app.js')).toBe(true);
  });
});

describe('serverDown', () => {
  // openclef#101: the proxy's own error page reached the screen instead
  // of the saved app while the server was down.
  it('takes the proxy\'s gateway errors as the server being unreachable', () => {
    expect([502, 503, 504].map(serverDown)).toEqual([true, true, true]);
  });
  it('lets every real answer through, errors included', () => {
    expect([200, 304, 401, 404, 500].map(serverDown)).toEqual([false, false, false, false, false]);
  });
});
