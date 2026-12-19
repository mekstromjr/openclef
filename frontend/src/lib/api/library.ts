/** The shared library: pieces, parts, tracks, keys and periods. */
import type { LookupState } from '$lib/lookup/lookup';
import type { SetlistRef } from './setlists';

// --- Library ---

// All 30 key signatures, circle-of-fifths order (matches the backend enum).
// Enharmonic keys are distinct on purpose: the spelling is what's printed.
export const MAJOR_KEYS = [
  'C major',
  'G major',
  'D major',
  'A major',
  'E major',
  'B major',
  'F# major',
  'C# major',
  'Cb major',
  'Gb major',
  'Db major',
  'Ab major',
  'Eb major',
  'Bb major',
  'F major'
] as const;
export const MINOR_KEYS = [
  'A minor',
  'E minor',
  'B minor',
  'F# minor',
  'C# minor',
  'G# minor',
  'D# minor',
  'A# minor',
  'Ab minor',
  'Eb minor',
  'Bb minor',
  'F minor',
  'C minor',
  'G minor',
  'D minor'
] as const;
export const OTHER_KEYS = ['Atonal', 'Modal', 'None', 'Multiple'] as const;
export const KEY_SIGNATURES = [...MAJOR_KEYS, ...MINOR_KEYS, ...OTHER_KEYS];

/** "Gb major" -> "G♭ major" for display; stored values keep ASCII. */
export function formatKey(key: string): string {
  return key.replace(/^([A-G])b/, '$1♭').replace(/^([A-G])#/, '$1♯');
}

export const PART_TYPES = ['Full Score', 'Conductor Score', 'Piano Reduction', 'Vocal Score', 'Part', 'Other'] as const;

export type PartType = (typeof PART_TYPES)[number];

export interface ArrangementSummary {
  id: string;
  title: string;
  subtitle: string | null;
  composer: string[];
  arranger: string[];
  instrumentation: string[];
  key_signature: string | null;
  period: string | null;
  difficulty: number | null;
  created_at: string;
  part_count: number;
  cover_part_id: string | null;
  cover_thumbnail_ready: boolean;
  /** The card's play button (openclef#95): the first recording, else the
   * first MIDI track. */
  listen_track_id?: string | null;
  /** Whether that track is MIDI (played by the synthesizer). */
  listen_track_midi?: boolean;
  /** Who added it, for reference only: the library is shared (openclef#85). */
  added_by: string | null;
  added_by_username: string | null;
}

export interface FacetCount {
  value: string;
  count: number;
}

export type FacetName = 'instrument' | 'composer' | 'key' | 'period' | 'difficulty' | 'tag';

export interface ArrangementList {
  items: ArrangementSummary[];
  total: number;
  page: number;
  page_size: number;
  facets: Record<FacetName, FacetCount[]>;
}

export const PERIODS = [
  'Medieval',
  'Renaissance',
  'Baroque',
  'Classical',
  'Early Romantic',
  'Romantic',
  'Late Romantic',
  'Modern',
  'Contemporary',
  'Various'
] as const;

export interface Part {
  id: string;
  arrangement_id: string;
  part_type: PartType;
  label: string;
  instrument: string | null;
  page_count: number;
  file_size_bytes: number;
  thumbnail_storage_key: string | null;
  /** Null once that account is deleted. */
  uploaded_by: string | null;
  created_at: string;
}

/** A practice track: an audio or MIDI file on a piece, maybe pinned to one
 * of its parts (openclef#95). */
export interface Track {
  id: string;
  arrangement_id: string;
  /** The part it's for, or null for the whole piece. */
  part_id: string | null;
  label: string;
  format: 'mp3' | 'm4a' | 'ogg' | 'wav' | 'flac' | 'midi';
  /** What the server read the file to be. */
  media_type: string;
  file_size_bytes: number;
  /** As the uploader's browser measured it. */
  duration_ms: number | null;
  uploaded_by: string | null;
  created_at: string;
}

export interface ArrangementDetail {
  id: string;
  title: string;
  subtitle: string | null;
  composer: string[];
  arranger: string[];
  lyricist: string[];
  instrumentation: string[];
  key_signature: string | null;
  opus_catalog_number: string | null;
  composition_year: number | null;
  language: string[];
  period: string | null;
  difficulty: number | null;
  notes: string | null;
  description: string | null;
  /** The MusicBrainz work it was matched to (openclef#42). */
  musicbrainz_work_id: string | null;
  external_links_jsonb: { type: string; url: string }[] | null;
  /** Where each value came from: user, pdf, filename or musicbrainz. */
  field_origins: Record<string, string>;
  /** A background MusicBrainz lookup under way or waiting (openclef#42). */
  lookup?: LookupState | null;
  /** Who added it, for reference only; null once that account is deleted. */
  added_by: string | null;
  created_at: string;
  parts: Part[];
  /** Practice tracks, oldest first. Older servers don't send it. */
  tracks?: Track[];
  tags: string[];
  /** Setlists this piece is on; deleting it leaves a "deleted" entry in each. */
  setlists: SetlistRef[];
  /** Setlists holding the piece that aren't shared with you (a count only). */
  hidden_setlist_count: number;
  added_by_username: string | null;
}

export type ArrangementPatch = Partial<
  Pick<
    ArrangementDetail,
    | 'title'
    | 'subtitle'
    | 'composer'
    | 'arranger'
    | 'lyricist'
    | 'instrumentation'
    | 'key_signature'
    | 'opus_catalog_number'
    | 'composition_year'
    | 'period'
    | 'difficulty'
    | 'notes'
    | 'tags'
  >
>;
