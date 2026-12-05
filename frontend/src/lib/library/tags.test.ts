import { describe, expect, it } from 'vitest';
import { addTag, cleanTag, freshSuggestions, removeTag, splitTyped, TAG_MAX_LENGTH } from './tags';

describe('cleanTag', () => {
  it('trims and collapses spaces', () => {
    expect(cleanTag('  Movie   Soundtrack ')).toBe('Movie Soundtrack');
  });
});

describe('addTag', () => {
  it('adds at the end', () => {
    expect(addTag(['Hymns'], ' Choral ')).toEqual(['Hymns', 'Choral']);
  });

  it('ignores blanks and any spelling already there', () => {
    expect(addTag(['Hymns'], '   ')).toEqual(['Hymns']);
    expect(addTag(['Hymns'], 'HYMNS')).toEqual(['Hymns']);
  });

  it('cuts a tag to the server limit', () => {
    expect(addTag([], 'x'.repeat(TAG_MAX_LENGTH + 5))[0]).toHaveLength(TAG_MAX_LENGTH);
  });

  it('leaves the list it was given alone', () => {
    const tags = ['Hymns'];
    addTag(tags, 'Choral');
    expect(tags).toEqual(['Hymns']);
  });
});

describe('removeTag', () => {
  it('removes any spelling', () => {
    expect(removeTag(['Hymns', 'Choral'], 'hymns')).toEqual(['Choral']);
  });
});

describe('splitTyped', () => {
  it('finishes tags at commas and keeps the rest', () => {
    expect(splitTyped('Hymns, Choral,  a ca')).toEqual({ done: ['Hymns', 'Choral'], rest: '  a ca' });
    expect(splitTyped('Hymns')).toEqual({ done: [], rest: 'Hymns' });
    expect(splitTyped(',,Hymns,')).toEqual({ done: ['Hymns'], rest: '' });
  });
});

describe('freshSuggestions', () => {
  it('drops chosen tags in any spelling and keeps the limit', () => {
    expect(freshSuggestions(['Hymns', 'Choral', 'Jazz'], ['hymns'])).toEqual(['Choral', 'Jazz']);
    expect(freshSuggestions(['a', 'b', 'c'], [], 2)).toEqual(['a', 'b']);
  });
});
