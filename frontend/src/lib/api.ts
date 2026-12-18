import type { LookupState } from '$lib/lookup/lookup';

/**
 * Tiny fetch wrapper that always sends cookies (so the session cookie
 * propagates) and JSON-encodes bodies. All API calls go through here.
 *
 * Throws ApiError on non-2xx responses; the message is the parsed
 * `detail` field if the server returned JSON, otherwise statusText.
 */
export class ApiError extends Error {
  status: number;
  detail: unknown;
  constructor(status: number, detail: unknown) {
    super(typeof detail === 'string' ? detail : `HTTP ${status}`);
    this.status = status;
    this.detail = detail;
  }
}

export interface RequestOptions {
  /** Give up after this long, throwing a TimeoutError. For calls with a
   * fallback (a copy saved on the device): a network that accepts the
   * connection but never answers would otherwise hang for a minute. */
  timeoutMs?: number;
}

async function request<T>(method: string, path: string, body?: unknown, options: RequestOptions = {}): Promise<T> {
  const r = await fetch(path, {
    method,
    credentials: 'include',
    headers: body !== undefined ? { 'Content-Type': 'application/json' } : undefined,
    body: body !== undefined ? JSON.stringify(body) : undefined,
    signal: options.timeoutMs ? AbortSignal.timeout(options.timeoutMs) : undefined
  });
  if (r.status === 204) return undefined as T;
  let payload: unknown;
  try {
    payload = await r.json();
  } catch {
    payload = null;
  }
  if (!r.ok) {
    const detail = (payload as { detail?: unknown })?.detail ?? r.statusText;
    throw new ApiError(r.status, detail);
  }
  return payload as T;
}

export const api = {
  get: <T>(path: string, options?: RequestOptions) => request<T>('GET', path, undefined, options),
  post: <T>(path: string, body?: unknown, options?: RequestOptions) => request<T>('POST', path, body, options),
  patch: <T>(path: string, body?: unknown) => request<T>('PATCH', path, body),
  put: <T>(path: string, body?: unknown, options?: RequestOptions) => request<T>('PUT', path, body, options),
  delete: <T>(path: string, body?: unknown) => request<T>('DELETE', path, body)
};

// --- Domain types (subset for Phase 1 auth surface) ---

export type UserRole = 'admin' | 'user';

export interface User {
  id: string;
  username: string;
  email: string | null;
  role: UserRole;
  created_at: string;
  updated_at: string;
  sso_linked: boolean;
  has_password: boolean;
}

export interface OidcConfig {
  enabled: boolean;
  provider_name: string;
}

/** Plain-language text for the `sso_error` codes the OIDC callback returns. */
export function ssoErrorMessage(code: string): string {
  switch (code) {
    case 'access_denied':
      return 'Sign-in was cancelled, or your account is not allowed to use OpenClef.';
    case 'session_expired':
      return 'The sign-in took too long. Please try again.';
    case 'link_requires_login':
      return 'Sign in with your OpenClef password first, then link single sign-on from Settings.';
    case 'sso_already_linked':
      return 'That single sign-on account is already linked to another OpenClef user.';
    case 'provider_unreachable':
      return 'The sign-in service could not be reached. Try again, or use your password.';
    default:
      return 'Single sign-on failed. Try again, or use your password.';
  }
}

/** Full-page navigation to start the SSO redirect dance. */
export function startSso(next = '/', link = false) {
  const query = new URLSearchParams({ next });
  if (link) query.set('link', '1');
  window.location.assign(`/api/v1/auth/oidc/login?${query}`);
}

export interface UserSettings {
  user_id: string;
  theme: 'light' | 'dark' | 'system';
  enrichment_default_enabled: boolean;
  enrichment_providers_jsonb: { provider: string; enabled: boolean }[];
  preferences_jsonb: Record<string, unknown>;
}

export interface SetupStatus {
  users_exist: boolean;
  /** A brand-new install may be filled from a backup (openclef#45). */
  can_restore?: boolean;
}

// --- Library ---

// All 30 key signatures, circle-of-fifths order (matches the backend enum).
// Enharmonic keys are distinct on purpose: the spelling is what's printed.
export const MAJOR_KEYS = [
  'C major', 'G major', 'D major', 'A major', 'E major', 'B major', 'F# major', 'C# major',
  'Cb major', 'Gb major', 'Db major', 'Ab major', 'Eb major', 'Bb major', 'F major'
] as const;
export const MINOR_KEYS = [
  'A minor', 'E minor', 'B minor', 'F# minor', 'C# minor', 'G# minor', 'D# minor', 'A# minor',
  'Ab minor', 'Eb minor', 'Bb minor', 'F minor', 'C minor', 'G minor', 'D minor'
] as const;
export const OTHER_KEYS = ['Atonal', 'Modal', 'None', 'Multiple'] as const;
export const KEY_SIGNATURES = [...MAJOR_KEYS, ...MINOR_KEYS, ...OTHER_KEYS];

/** "Gb major" -> "G♭ major" for display; stored values keep ASCII. */
export function formatKey(key: string): string {
  return key.replace(/^([A-G])b/, '$1♭').replace(/^([A-G])#/, '$1♯');
}

export const PART_TYPES = [
  'Full Score', 'Conductor Score', 'Piano Reduction', 'Vocal Score', 'Part', 'Other'
] as const;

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
  'Medieval', 'Renaissance', 'Baroque', 'Classical', 'Early Romantic',
  'Romantic', 'Late Romantic', 'Modern', 'Contemporary', 'Various'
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

// --- Sharing (openclef#62) ---

/** Another account: a name to share a setlist with or add to a group. */
export interface Person {
  id: string;
  username: string;
}

// --- Groups (openclef#63) ---

export interface GroupRef {
  id: string;
  name: string;
}

/** A group I'm in. Owning one makes me a member too. */
export interface Group extends GroupRef {
  owner: Person;
  members: Person[];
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

export interface UploadMetadata {
  title?: string;
  composer?: string[];
  arranger?: string[];
  instrumentation?: string[];
  key_signature?: string;
  difficulty?: number;
  tags?: string[];
  lyricist?: string[];
  opus_catalog_number?: string;
  composition_year?: number;
  language?: string[];
  musicbrainz_work_id?: string;
  external_links_jsonb?: { type: string; url: string }[];
}

/**
 * POST a multipart form with upload progress. XMLHttpRequest rather than
 * fetch, because fetch can't report upload progress.
 */
function postMultipart<T>(url: string, form: FormData, onProgress?: (fraction: number) => void): Promise<T> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open('POST', url);
    xhr.withCredentials = true;
    xhr.upload.onprogress = (event) => {
      if (event.lengthComputable) onProgress?.(event.loaded / event.total);
    };
    xhr.onload = () => {
      let payload: unknown = null;
      try {
        payload = JSON.parse(xhr.responseText);
      } catch {
        /* non-JSON error body */
      }
      if (xhr.status >= 200 && xhr.status < 300) resolve(payload as T);
      else reject(new ApiError(xhr.status, (payload as { detail?: unknown })?.detail ?? xhr.statusText));
    };
    xhr.onerror = () => reject(new ApiError(0, 'network_error'));
    xhr.send(form);
  });
}

/** Check (dry run) or restore a backup archive into an empty install
 * (openclef#45): from the setup wizard or Settings. */
export function uploadRestore<T>(
  endpoint: '/api/v1/setup/restore' | '/api/v1/admin/restore',
  file: File,
  options: { dryRun: boolean; onProgress?: (fraction: number) => void }
): Promise<T> {
  const form = new FormData();
  form.append('file', file);
  return postMultipart<T>(`${endpoint}${options.dryRun ? '?dry_run=true' : ''}`, form, options.onProgress);
}

/** Upload one PDF as a new arrangement. */
export function uploadArrangement(
  file: File,
  options: {
    metadata?: UploadMetadata;
    partType?: PartType;
    /** Metadata fields whose values came from a MusicBrainz lookup. */
    origins?: string[];
    /** Look the piece up on MusicBrainz afterwards; uploads sharing a batch
     * id are reported in one notification (openclef#42). */
    lookUp?: { batch: string };
    onProgress?: (fraction: number) => void;
  }
): Promise<{ arrangement: { id: string; title: string } }> {
  const form = new FormData();
  form.append('file', file);
  if (options.metadata && Object.keys(options.metadata).length > 0) {
    form.append('metadata', JSON.stringify(options.metadata));
  }
  if (options.partType) form.append('part_type', options.partType);
  if (options.origins?.length) form.append('origins', JSON.stringify(options.origins));
  if (options.lookUp) {
    form.append('enrich', 'true');
    form.append('batch', options.lookUp.batch);
  }
  return postMultipart('/api/v1/arrangements/upload', form, options.onProgress);
}

/** Add another part (e.g. the cello part) to an arrangement. */
export function uploadPart(
  arrangementId: string,
  file: File,
  options: { partType?: PartType; label?: string; instrument?: string; onProgress?: (fraction: number) => void }
): Promise<Part> {
  const form = new FormData();
  form.append('file', file);
  if (options.partType) form.append('part_type', options.partType);
  if (options.label?.trim()) form.append('label', options.label.trim());
  if (options.instrument?.trim()) form.append('instrument', options.instrument.trim());
  return postMultipart(`/api/v1/arrangements/${arrangementId}/parts`, form, options.onProgress);
}

/** Add a practice track to a piece, optionally pinned to one of its parts. */
export function uploadTrack(
  arrangementId: string,
  file: File,
  options: { label?: string; partId?: string | null; durationMs?: number | null; onProgress?: (fraction: number) => void }
): Promise<Track> {
  const form = new FormData();
  form.append('file', file);
  if (options.label?.trim()) form.append('label', options.label.trim());
  if (options.partId) form.append('part_id', options.partId);
  if (options.durationMs != null) form.append('duration_ms', String(Math.round(options.durationMs)));
  return postMultipart(`/api/v1/arrangements/${arrangementId}/tracks`, form, options.onProgress);
}

/** Human-readable message for an upload failure. */
export function uploadErrorMessage(error: unknown): string {
  if (!(error instanceof ApiError)) return 'Upload failed.';
  switch (error.status) {
    case 0:
      return 'Network error. Check your connection and try again.';
    case 401:
      return 'Your session expired. Sign in again.';
    case 413:
      return 'This PDF is larger than the upload limit.';
    case 415:
      return error.detail === 'not_a_pdf'
        ? 'This file is not a PDF.'
        : 'This PDF could not be read. It may be damaged.';
    default:
      return `Upload failed (${error.status}).`;
  }
}

// --- Setlists ---

export interface SetlistRef {
  id: string;
  name: string;
}

export interface SetlistEntry {
  /** Stable per entry: saving sends existing entries back by id. */
  id: string;
  position: number;
  /** Added by this viewer: a contributor may remove only these. */
  yours: boolean;
  /**
   * False when this viewer can't open the piece. `removed` then says why,
   * if the viewer saw the piece before: "deleted" (by `removed_by`) or
   * "unshared" (its owner `removed_by` no longer shares it with them), with
   * `title` as it was. Otherwise everything but the position is withheld.
   * The player skips these with `playable`.
   */
  available: boolean;
  removed: 'deleted' | 'unshared' | null;
  removed_by: string | null;
  arrangement_id: string | null;
  title: string | null;
  subtitle: string | null;
  composer: string[];
  /** The part chosen for this entry; null opens the piece's cover part. */
  part_id: string | null;
  /** The part that will actually open (null only if the piece has no parts). */
  effective_part_id: string | null;
  part_label: string | null;
  page_count: number | null;
  /** Size of the file the viewer gets (openclef#87); null with no part. */
  view_bytes?: number | null;
  /** False while the server is still making the viewing copy (openclef#90). */
  view_ready?: boolean;
  thumbnail_ready: boolean;
}

export interface SetlistSummary {
  id: string;
  name: string;
  owner_id: string;
  owner_username: string;
  item_count: number;
  created_at: string;
  updated_at: string;
  /** Add pieces and reorder: the owner, an admin, or a contribute share. */
  can_edit: boolean;
  /** Rename and delete: the owner or an admin. Sharing is the owner's alone. */
  can_manage: boolean;
  /** Shared with anyone: then everyone adds only pieces they own. */
  shared: boolean;
}

export interface SetlistDetail extends SetlistSummary {
  items: SetlistEntry[];
}

/** A piece to add to a setlist. */
export interface SetlistItemWrite {
  arrangement_id: string;
  part_id: string | null;
}

/** An entry already on the setlist; leave `part_id` out to keep its part. */
export interface SetlistItemKeep {
  id: string;
  part_id?: string | null;
}

export type SharePermission = 'view' | 'contribute';

/** How the viewer reaches an item (openclef#84): their own routes only. */
export interface AccessReason {
  kind: 'owner' | 'group' | 'direct';
  id: string | null;
  name: string | null;
  permission: SharePermission | null;
}

export interface AccessInfo {
  owner: Person;
  reasons: AccessReason[];
}

/** Someone asked the owner to share an item with another person. */
export interface ShareRequest {
  id: string;
  requester: Person;
  target: Person;
  created_at: string;
}

export interface SetlistShare {
  id: string;
  user: Person | null;
  group: GroupRef | null;
  permission: SharePermission;
}

/** The dry run before sharing: pieces this audience won't get. */
export interface SetlistShareCheck {
  held_back: { arrangement_id: string; title: string }[];
  /** Held-back pieces the owner can't see themselves (counted, not named). */
  hidden_count: number;
}

export const SETLIST_MAX_ITEMS = 200;

/** The setlist with only the entries this viewer can open, for the player. */
export function playable(setlist: SetlistDetail): SetlistDetail {
  return { ...setlist, items: setlist.items.filter((item) => item.available) };
}

export function setlistErrorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    if (['item_not_found', 'duplicate_item', 'item_hidden'].includes(error.detail as string))
      return 'This setlist changed somewhere else. Reload to see the latest version.';
    if (error.status === 409) return 'This setlist changed somewhere else. Reload to see the latest version.';
    if (error.detail === 'not_your_entry') return 'You can remove only the pieces you added.';
    if (error.detail === 'cannot_contribute') return "This setlist is shared with you to view, not to change.";
    if (error.status === 403) return 'Only the owner of this setlist (or an admin) can change it.';
    if (error.detail === 'setlist_full') return `A setlist holds at most ${SETLIST_MAX_ITEMS} pieces.`;
    if (error.detail === 'arrangement_not_found') return "One of these pieces no longer exists or isn't shared with you. Reload and try again.";
    if (error.status === 404) return "This setlist doesn't exist or isn't shared with you.";
  }
  return 'Saving failed. Try again.';
}

// --- Deleting an account (openclef#65) ---

/** A setlist shared with someone: it moves to a new owner. */
export interface DeletionSetlist {
  id: string;
  name: string;
  suggested_owner: Person;
}

export interface DeletionGroup {
  id: string;
  name: string;
  members: Person[];
  suggested_owner: Person;
}

export interface DeletionPlan {
  user: Person;
  setlists: DeletionSetlist[];
  groups: DeletionGroup[];
  /** What nobody else holds, so goes with the account. */
  deleted: { arrangements: number; setlists: number; groups: number };
  /** Pieces the account added: they stay in the shared library. */
  pieces_kept: number;
}

/** New owners by item id; anything left out goes to its default. */
export interface UserDeletion {
  setlists: Record<string, string>;
  groups: Record<string, string>;
}
