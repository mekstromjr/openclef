// Finding piece details on MusicBrainz (openclef#42): the rules the
// picker follows. The server decides matches and never overwrites a typed
// value; these decide what the picker shows and offers.
import { ApiError, formatKey } from '$lib/api';

export interface Candidate {
  id: string;
  title: string;
  disambiguation: string;
  type: string | null;
  composer: string[];
  arranger: string[];
  lyricist: string[];
  catalogue: string[];
  /** Passed the strict check: composer, title and catalogue agree. */
  passes: boolean;
}

export interface CandidateList {
  candidates: Candidate[];
  /** Set when exactly one candidate passes. */
  best: string | null;
}

export type FieldValue = string | string[] | number | null | undefined;

export interface WorkProposal {
  work_id: string;
  url: string;
  fields: Record<string, FieldValue>;
  links: { type: string; url: string }[];
}

/** Fields a lookup can fill, in the order the picker lists them. */
export const FIELDS = [
  'title',
  'composer',
  'lyricist',
  'arranger',
  'key_signature',
  'opus_catalog_number',
  'composition_year',
  'language'
] as const;
export type Field = (typeof FIELDS)[number];

export const FIELD_LABELS: Record<Field, string> = {
  title: 'Title',
  composer: 'Composer',
  lyricist: 'Lyricist',
  arranger: 'Arranger',
  key_signature: 'Key',
  opus_catalog_number: 'Catalogue',
  composition_year: 'Year composed',
  language: 'Language'
};

export function isEmpty(value: FieldValue): boolean {
  return value === null || value === undefined || value === '' || (Array.isArray(value) && value.length === 0);
}

/** A value may be replaced unless someone typed it. Same rule as the server. */
export function canFill(current: FieldValue, origin: string | undefined): boolean {
  return isEmpty(current) || origin !== 'user';
}

export function sameValue(a: FieldValue, b: FieldValue): boolean {
  if (isEmpty(a) && isEmpty(b)) return true;
  if (Array.isArray(a) && Array.isArray(b)) return a.length === b.length && a.every((v, i) => v === b[i]);
  return a === b;
}

export function showValue(field: Field, value: FieldValue): string {
  if (isEmpty(value)) return '';
  if (Array.isArray(value)) return value.join('; ');
  if (field === 'key_signature') return formatKey(String(value));
  return String(value);
}

export interface Change {
  field: Field;
  label: string;
  current: string;
  proposed: string;
  /** False when someone typed the current value: it stays. */
  fillable: boolean;
}

/** What choosing a work would change: fields the work has that differ
 * from the piece. Typed values are listed but can't be ticked. */
export function changes(
  proposed: Record<string, FieldValue>,
  current: Partial<Record<Field, FieldValue>>,
  origins: Record<string, string>
): Change[] {
  return FIELDS.filter((field) => !isEmpty(proposed[field]) && !sameValue(proposed[field], current[field])).map(
    (field) => ({
      field,
      label: FIELD_LABELS[field],
      current: showValue(field, current[field]),
      proposed: showValue(field, proposed[field]),
      fillable: canFill(current[field], origins[field])
    })
  );
}

/** Ticked to begin with: every change that may be made. */
export function defaultPicks(list: Change[]): Field[] {
  return list.filter((c) => c.fillable).map((c) => c.field);
}

/** The picker's keys: 1-9 choose a candidate, n is "none of these".
 * Never while typing in a field, and never with a modifier held. */
export function pickKey(event: {
  key: string;
  target: EventTarget | null;
  ctrlKey?: boolean;
  metaKey?: boolean;
  altKey?: boolean;
}): number | 'none' | null {
  if (event.ctrlKey || event.metaKey || event.altKey) return null;
  const target = event.target as HTMLElement | null;
  if (target && (target.isContentEditable || ['INPUT', 'TEXTAREA', 'SELECT'].includes(target.tagName))) return null;
  if (/^[1-9]$/.test(event.key)) return Number(event.key) - 1;
  if (event.key === 'n' || event.key === 'N') return 'none';
  return null;
}

/** Fields whose value is still what the lookup put there: the upload says
 * so, and a later lookup may replace them. An edited one is the person's. */
export function lookupHints(
  filled: Partial<Record<Field, FieldValue>>,
  now: Partial<Record<Field, FieldValue>>
): Field[] {
  return FIELDS.filter((field) => field in filled && !isEmpty(filled[field]) && sameValue(filled[field], now[field]));
}

/** One line under a candidate: its composer, catalogue number and note. */
export function candidateLine(candidate: Candidate): string {
  return [
    candidate.composer.join('; '),
    candidate.arranger.length ? `arr. ${candidate.arranger.join('; ')}` : '',
    candidate.catalogue[0] ?? '',
    candidate.disambiguation
  ]
    .filter(Boolean)
    .join(' · ');
}

export function lookupError(error: unknown): string {
  if (error instanceof ApiError && error.status === 503) return "Couldn't reach MusicBrainz. Try again, or fill the details in yourself.";
  if (error instanceof ApiError && error.status === 404) return 'MusicBrainz no longer has that work.';
  return 'The lookup failed. Try again.';
}

/** The lookup's search, from what the piece or form says. */
export function searchParams(query: {
  title: string;
  composer: string[];
  arranger?: string[];
  catalogue?: string | null;
}): URLSearchParams {
  const params = new URLSearchParams({ title: query.title.trim() });
  for (const name of query.composer) if (name.trim()) params.append('composer', name.trim());
  for (const name of query.arranger ?? []) if (name.trim()) params.append('arranger', name.trim());
  if (query.catalogue?.trim()) params.set('catalogue', query.catalogue.trim());
  return params;
}

/** A background lookup the piece page shows (openclef#42): under way, or
 * done with works to suggest. */
export interface LookupState {
  job_id: string;
  status: 'pending' | 'running' | 'succeeded' | string;
  candidates: Candidate[];
  best: string | null;
}

export function stillLooking(state: LookupState | null | undefined): boolean {
  return state?.status === 'pending' || state?.status === 'running';
}

/** What the piece page says about its lookup, or null for nothing. */
export function suggestionLine(state: LookupState | null | undefined): string | null {
  if (!state) return null;
  if (stillLooking(state)) return 'Looking this piece up on MusicBrainz…';
  if (state.status !== 'succeeded' || !state.candidates.length) return null;
  const best = state.candidates.find((c) => c.id === state.best);
  // Work titles often carry their own quotation marks (“Moonlight”), so
  // the title isn't quoted again.
  if (best) return `MusicBrainz found: ${best.title}`;
  const n = state.candidates.length;
  return `MusicBrainz found ${n} possible ${n === 1 ? 'work' : 'works'}.`;
}

/** The suggestion as the picker's list, so it opens without searching again. */
export function savedList(state: LookupState): CandidateList {
  return { candidates: state.candidates, best: state.best };
}
