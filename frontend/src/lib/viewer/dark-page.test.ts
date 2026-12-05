import { describe, expect, it } from 'vitest';
import { BUDGET_MS, DarkBudget, RECENT, darkColor, darkenPixels, pageLook } from './dark-page';

const pixels = (...values: number[][]) => new Uint8ClampedArray(values.flat());

describe('darkenPixels', () => {
  it('turns paper black and ink white', () => {
    const data = pixels([255, 255, 255, 255], [0, 0, 0, 255]);
    darkenPixels(data);
    expect([...data]).toEqual([0, 0, 0, 255, 255, 255, 255, 255]);
  });

  it('turns greys over, so soft edges stay soft', () => {
    const data = pixels([200, 200, 200, 255], [64, 64, 64, 255]);
    darkenPixels(data);
    expect([...data]).toEqual([55, 55, 55, 255, 191, 191, 191, 255]);
  });

  it('keeps a colour its colour', () => {
    // Pure red: lightness one half, unchanged.
    const data = pixels([255, 0, 0, 255], [0, 0, 255, 255]);
    darkenPixels(data);
    expect([...data]).toEqual([255, 0, 0, 255, 0, 0, 255, 255]);
  });

  it('turns a pale highlight deeper, same hue', () => {
    // Pale yellow (255, 255, 128) -> (127, 127, 0): still yellow.
    const data = pixels([255, 255, 128, 255]);
    darkenPixels(data);
    expect([...data]).toEqual([127, 127, 0, 255]);
  });

  it('moves each channel by the same amount, keeping alpha', () => {
    const data = pixels([30, 120, 200, 77]);
    darkenPixels(data);
    // 255 - 200 - 30 = 25.
    expect([...data]).toEqual([55, 145, 225, 77]);
  });

  it('turns every pixel, the last included', () => {
    const data = pixels([255, 255, 255, 255], [255, 255, 255, 255], [10, 10, 10, 255]);
    darkenPixels(data);
    expect([...data.slice(8)]).toEqual([245, 245, 245, 255]);
  });
});

describe('darkColor', () => {
  it('matches what a page pixel of that colour becomes', () => {
    for (const hex of ['#1a1a1a', '#c0262d', '#1f5fbf', '#1e8a4c', '#f2c200', '#e0569b', '#ffffff', '#000000']) {
      const value = Number.parseInt(hex.slice(1), 16);
      const data = pixels([(value >> 16) & 255, (value >> 8) & 255, value & 255, 255]);
      darkenPixels(data);
      const expected = '#' + [...data.slice(0, 3)].map((c) => c.toString(16).padStart(2, '0')).join('');
      expect(darkColor(hex)).toBe(expected);
    }
  });

  it('turns black pen notes light', () => {
    expect(darkColor('#1a1a1a')).toBe('#e5e5e5');
    expect(darkColor('#000000')).toBe('#ffffff');
    expect(darkColor('#0a0b0c')).toBe('#f3f4f5');
  });
});

describe('DarkBudget', () => {
  it('stays quick while the average is within budget', () => {
    const budget = new DarkBudget();
    for (let count = 0; count < 10; count++) budget.record(BUDGET_MS);
    expect(budget.slow).toBe(false);
  });

  it('turns slow once the recent average passes the budget', () => {
    const budget = new DarkBudget();
    budget.record(BUDGET_MS + 3);
    budget.record(BUDGET_MS);
    expect(budget.slow).toBe(false);
    budget.record(BUDGET_MS);
    expect(budget.slow).toBe(true);
  });

  it('waits for enough pages: one slow first page is not a slow device', () => {
    const budget = new DarkBudget();
    budget.record(BUDGET_MS * 10);
    expect(budget.slow).toBe(false);
    for (let count = 1; count < RECENT - 1; count++) budget.record(0);
    expect(budget.slow).toBe(false);
  });

  it('averages only the latest pages', () => {
    const budget = new DarkBudget();
    // A slow start that leaves the average at the budget, then quick
    // pages: the slow one ages out.
    budget.record(BUDGET_MS + 2);
    for (let count = 0; count < RECENT; count++) budget.record(BUDGET_MS - 1);
    expect(budget.slow).toBe(false);
    budget.record(BUDGET_MS + 10);
    budget.record(BUDGET_MS + 10);
    expect(budget.slow).toBe(true);
  });

  it('notices a device that turns slow after many quick pages', () => {
    const budget = new DarkBudget();
    for (let count = 0; count < 20; count++) budget.record(10);
    for (let count = 0; count < RECENT; count++) budget.record(BUDGET_MS + 1);
    expect(budget.slow).toBe(true);
  });

  it('uses the budget set in openclef#41', () => {
    expect(BUDGET_MS).toBe(250);
  });

  it('stays slow for the session', () => {
    const budget = new DarkBudget();
    for (let count = 0; count < RECENT; count++) budget.record(BUDGET_MS * 2);
    for (let count = 0; count < 10; count++) budget.record(0);
    expect(budget.slow).toBe(true);
  });
});

describe('pageLook', () => {
  it('draws pages as printed, darkened, or by the filter', () => {
    expect(pageLook(false, false)).toBe('light');
    expect(pageLook(false, true)).toBe('light');
    expect(pageLook(true, false)).toBe('dark');
    expect(pageLook(true, true)).toBe('filter');
  });
});
