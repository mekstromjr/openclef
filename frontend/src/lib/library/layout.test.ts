import { describe, expect, it } from 'vitest';
import { initialLayout, PHONE_MAX_WIDTH } from './layout';

describe('initialLayout', () => {
  it('starts a phone on the list', () => {
    expect(initialLayout(null, 375)).toBe('list');
    expect(initialLayout(null, PHONE_MAX_WIDTH - 1)).toBe('list');
  });

  it('starts anything wider on the grid', () => {
    expect(initialLayout(null, PHONE_MAX_WIDTH)).toBe('grid');
    expect(initialLayout(null, 1024)).toBe('grid');
  });

  it('keeps a choice made on this device, at any width', () => {
    expect(initialLayout('grid', 375)).toBe('grid');
    expect(initialLayout('list', 1440)).toBe('list');
  });

  it('ignores a stored value it does not know', () => {
    expect(initialLayout('cards', 375)).toBe('list');
    expect(initialLayout('', 1024)).toBe('grid');
  });
});
