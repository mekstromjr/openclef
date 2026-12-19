import { describe, expect, it } from 'vitest';
import { choicesWithNotes, downloadName, exportUrl } from './export';
import { history, type Stroke } from './strokes';
import type { Layer } from './annotator.svelte';

const line: Stroke = { tool: 'pen', color: 'black', width: 1.6, points: [1, 2, 3, 4] };

function layer(mine: boolean, visibility: 'private' | 'general', strokes: Stroke[], page = 1): Layer {
  return {
    id: `${mine}-${visibility}-${page}`,
    page_number: page,
    visibility,
    author_id: mine ? 'me' : 'them',
    author_username: mine ? 'me' : 'them',
    mine,
    revision_id: 'r',
    strokes,
    updated_at: ''
  };
}

describe('choicesWithNotes', () => {
  it('finds each kind of layer that has strokes', () => {
    const layers = [layer(true, 'private', [line]), layer(true, 'general', []), layer(false, 'general', [line])];
    expect(choicesWithNotes(layers, {})).toEqual(new Set(['minePrivate', 'others']));
    expect(choicesWithNotes([layer(true, 'general', [line], 2)], {})).toEqual(new Set(['mineGeneral']));
  });

  it('uses your notes as you have changed them', () => {
    const layers = [layer(true, 'private', [line])];
    expect(choicesWithNotes(layers, { '1:private': history([]) })).toEqual(new Set());
    expect(choicesWithNotes([], { '3:general': history([line]) })).toEqual(new Set(['mineGeneral']));
    // An edit on another page leaves this page's saved notes counted.
    expect(choicesWithNotes(layers, { '2:private': history([]) })).toEqual(new Set(['minePrivate']));
  });

  it("finds nothing in others' empty layers", () => {
    expect(choicesWithNotes([layer(false, 'general', [])], {})).toEqual(new Set());
  });
});

describe('exportUrl', () => {
  it('asks for the chosen layers only, in a fixed order', () => {
    expect(exportUrl('p1', new Set(['others', 'minePrivate']))).toBe(
      '/api/v1/parts/p1/export?mine_private=true&others=true'
    );
    expect(exportUrl('p1', new Set(['mineGeneral']))).toBe('/api/v1/parts/p1/export?mine_general=true');
    expect(exportUrl('p1', new Set())).toBe('/api/v1/parts/p1/export');
  });
});

describe('downloadName', () => {
  it('prefers the UTF-8 name', () => {
    const header = `attachment; filename="Fur Elise (notes).pdf"; filename*=UTF-8''F%C3%BCr%20Elise%20%28notes%29.pdf`;
    expect(downloadName(header, 'x.pdf')).toBe('Für Elise (notes).pdf');
  });

  it('falls back to the plain name, then the given one', () => {
    expect(downloadName('attachment; filename="Trio (notes).pdf"', 'x.pdf')).toBe('Trio (notes).pdf');
    expect(downloadName(`attachment; filename="Trio.pdf"; filename*=UTF-8''%E0%A4%A`, 'x.pdf')).toBe('Trio.pdf');
    expect(downloadName(null, 'x.pdf')).toBe('x.pdf');
    expect(downloadName('attachment', 'x.pdf')).toBe('x.pdf');
  });
});
