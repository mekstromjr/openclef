import { describe, expect, it } from 'vitest';
import { ApiError } from '$lib/api';
import {
  canFill,
  candidateLine,
  changes,
  defaultPicks,
  lookupError,
  lookupHints,
  pickKey,
  savedList,
  searchParams,
  showValue,
  stillLooking,
  suggestionLine,
  type Candidate,
  type LookupState
} from './lookup';

const proposed = {
  title: 'Sonata for Piano no. 14, op. 27 no. 2',
  composer: ['Beethoven, Ludwig van'],
  key_signature: 'C# minor',
  opus_catalog_number: 'op. 27 no. 2',
  composition_year: 1801
};

describe('canFill', () => {
  it('fills empty values and values nobody typed', () => {
    expect(canFill(null, 'user')).toBe(true);
    expect(canFill([], 'user')).toBe(true);
    expect(canFill('', 'user')).toBe(true);
    expect(canFill('From the PDF', 'pdf')).toBe(true);
    expect(canFill('From a lookup', 'musicbrainz')).toBe(true);
    expect(canFill('No record', undefined)).toBe(true);
  });
  it('never a typed value', () => {
    expect(canFill('Moonlight Sonata', 'user')).toBe(false);
    expect(canFill(['Beethoven'], 'user')).toBe(false);
    expect(canFill(1801, 'user')).toBe(false);
  });
});

describe('changes', () => {
  it('lists what differs, in field order, typed values locked', () => {
    const list = changes(
      proposed,
      {
        title: 'Moonlight Sonata',
        composer: ['Beethoven, Ludwig van'],
        key_signature: 'D major',
        composition_year: null
      },
      { title: 'user', composer: 'user', key_signature: 'pdf' }
    );
    expect(list.map((c) => c.field)).toEqual(['title', 'key_signature', 'opus_catalog_number', 'composition_year']);
    expect(list.find((c) => c.field === 'title')?.fillable).toBe(false);
    expect(list.find((c) => c.field === 'key_signature')).toMatchObject({
      current: 'D major',
      proposed: 'C♯ minor',
      fillable: true
    });
    expect(defaultPicks(list)).toEqual(['key_signature', 'opus_catalog_number', 'composition_year']);
  });
  it('leaves out fields the work has nothing for', () => {
    expect(changes({ title: 'X', lyricist: [] }, {}, {}).map((c) => c.field)).toEqual(['title']);
  });
});

describe('showValue', () => {
  it('joins people and spells keys', () => {
    expect(showValue('composer', ['Bach, J. S.', 'Gounod, Charles'])).toBe('Bach, J. S.; Gounod, Charles');
    expect(showValue('key_signature', 'Eb major')).toBe('E♭ major');
    expect(showValue('composition_year', 1801)).toBe('1801');
    expect(showValue('lyricist', null)).toBe('');
  });
});

describe('pickKey', () => {
  const on = (key: string, target: Partial<HTMLElement> = { tagName: 'DIV' }, mods = {}) =>
    pickKey({ key, target: target as EventTarget, ...mods });
  it('numbers pick, n is none', () => {
    expect(on('1')).toBe(0);
    expect(on('9')).toBe(8);
    expect(on('n')).toBe('none');
    expect(on('N')).toBe('none');
    expect(on('0')).toBeNull();
    expect(on('x')).toBeNull();
  });
  it('never while typing or with a modifier', () => {
    expect(on('1', { tagName: 'INPUT' })).toBeNull();
    expect(on('n', { tagName: 'TEXTAREA' })).toBeNull();
    expect(on('2', { tagName: 'SELECT' })).toBeNull();
    expect(on('n', { tagName: 'DIV', isContentEditable: true })).toBeNull();
    expect(on('1', undefined, { metaKey: true })).toBeNull();
    expect(on('1', undefined, { ctrlKey: true })).toBeNull();
    expect(on('1', undefined, { altKey: true })).toBeNull();
  });
});

describe('lookupHints', () => {
  it('names fields still holding the looked-up value', () => {
    const filled = { title: 'Sonata', composer: ['Beethoven, Ludwig van'], key_signature: 'C# minor' };
    expect(
      lookupHints(filled, { title: 'Sonata', composer: ['Beethoven, Ludwig van'], key_signature: 'C# minor' })
    ).toEqual(['title', 'composer', 'key_signature']);
  });
  it('drops a field once it is edited', () => {
    const filled = { title: 'Sonata', key_signature: 'C# minor' };
    expect(lookupHints(filled, { title: 'Moonlight', key_signature: 'C# minor' })).toEqual(['key_signature']);
    expect(lookupHints(filled, { title: 'Sonata', key_signature: '' })).toEqual(['title']);
  });
  it('never names a field the lookup left alone', () => {
    expect(lookupHints({ title: '' }, { title: '' })).toEqual([]);
    expect(lookupHints({}, { title: 'Sonata' })).toEqual([]);
  });
});

describe('candidateLine', () => {
  it('shows what tells candidates apart', () => {
    expect(
      candidateLine({
        id: '1',
        title: 'Moonlight Sonata',
        disambiguation: 'orch. Stokowski',
        type: null,
        composer: ['Beethoven, Ludwig van'],
        arranger: ['Stokowski, Leopold'],
        lyricist: [],
        catalogue: ['op. 27 no. 2'],
        passes: false
      })
    ).toBe('Beethoven, Ludwig van · arr. Stokowski, Leopold · op. 27 no. 2 · orch. Stokowski');
  });
});

describe('searchParams', () => {
  it('sends the title, each name and the catalogue number', () => {
    const params = searchParams({
      title: ' Sonata ',
      composer: ['Beethoven', ' '],
      arranger: [],
      catalogue: 'op. 27 no. 2'
    });
    expect(params.toString()).toBe('title=Sonata&composer=Beethoven&catalogue=op.+27+no.+2');
  });
});

describe('lookupError', () => {
  it('says MusicBrainz is unreachable on a 503', () => {
    expect(lookupError(new ApiError(503, 'lookup_unavailable'))).toMatch(/MusicBrainz/);
    expect(lookupError(new ApiError(404, 'work_not_found'))).toMatch(/no longer/);
    expect(lookupError(new Error('x'))).toMatch(/failed/);
  });
});

describe('suggestionLine', () => {
  const work = (id: string, title: string): Candidate => ({
    id,
    title,
    disambiguation: '',
    type: 'Sonata',
    composer: [],
    arranger: [],
    lyricist: [],
    catalogue: [],
    passes: false
  });
  const state = (status: string, candidates: Candidate[] = [], best: string | null = null): LookupState => ({
    job_id: 'j',
    status,
    candidates,
    best
  });

  it('says a lookup is under way', () => {
    expect(suggestionLine(state('pending'))).toBe('Looking this piece up on MusicBrainz…');
    expect(suggestionLine(state('running'))).toBe('Looking this piece up on MusicBrainz…');
    expect(stillLooking(state('running'))).toBe(true);
    expect(stillLooking(state('succeeded'))).toBe(false);
    expect(stillLooking(null)).toBe(false);
  });

  it('names the one match', () => {
    const found = state('succeeded', [work('a', 'Other'), work('b', 'Moonlight')], 'b');
    expect(suggestionLine(found)).toBe('MusicBrainz found: Moonlight');
  });

  it('counts the works when none is the one', () => {
    expect(suggestionLine(state('succeeded', [work('a', 'A'), work('b', 'B')]))).toBe(
      'MusicBrainz found 2 possible works.'
    );
    expect(suggestionLine(state('succeeded', [work('a', 'A')]))).toBe('MusicBrainz found 1 possible work.');
  });

  it('says nothing otherwise', () => {
    expect(suggestionLine(null)).toBeNull();
    expect(suggestionLine(state('succeeded'))).toBeNull();
    expect(suggestionLine(state('failed', [work('a', 'A')]))).toBeNull();
  });

  it('opens the picker on the saved works', () => {
    const found = state('succeeded', [work('a', 'A')], 'a');
    expect(savedList(found)).toEqual({ candidates: found.candidates, best: 'a' });
  });
});
