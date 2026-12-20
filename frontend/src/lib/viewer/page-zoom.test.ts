import { describe, expect, it } from 'vitest';
import { cappedViewport, scoreTouch, viewerTouch, visibleCorner, zoomedIn } from './page-zoom';

describe('page zoom', () => {
  it('counts as zoomed only past rounding', () => {
    expect(zoomedIn(1)).toBe(false);
    expect(zoomedIn(1.005)).toBe(false);
    expect(zoomedIn(1.5)).toBe(true);
    expect(zoomedIn(undefined)).toBe(false);
  });
  it('lets the browser zoom back out only while zoomed', () => {
    expect(viewerTouch(false)).toBe('pan-x pan-y');
    expect(viewerTouch(true)).toBe('auto');
    expect(scoreTouch(false, false)).toBe('pan-y');
    expect(scoreTouch(true, false)).toBe('auto');
    expect(scoreTouch(true, true)).toBe('none');
  });
  it('puts the reset button in the visible corner at normal size', () => {
    expect(visibleCorner({ offsetLeft: 100, offsetTop: 200, width: 300, scale: 3 })).toEqual({
      left: 396,
      top: 204,
      scale: 1 / 3
    });
  });
  it('caps the viewport once, keeping the rest', () => {
    expect(cappedViewport('width=device-width, initial-scale=1')).toBe(
      'width=device-width, initial-scale=1, maximum-scale=1'
    );
    expect(cappedViewport('width=device-width, maximum-scale=5')).toBe('width=device-width, maximum-scale=1');
  });
});
