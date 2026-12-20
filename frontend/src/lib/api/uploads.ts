/** Uploading PDFs, parts, tracks and backup archives, with progress. */
import { ApiError, errorBody } from './client';
import type { Part, PartType, Track } from './library';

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
      else
        reject(
          new ApiError(xhr.status, (payload as { detail?: unknown })?.detail ?? xhr.statusText, errorBody(payload))
        );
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
  options: {
    label?: string;
    partId?: string | null;
    durationMs?: number | null;
    onProgress?: (fraction: number) => void;
  }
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
