/**
 * Download a part with its notes drawn in (openclef#67): the rules, apart
 * from the DOM so they can be tested. The server draws the notes (backend
 * services/pdf_export.py); this picks which layers and names the file.
 */
import type { History } from './strokes';
import type { Layer } from './annotator.svelte';

export type NotesChoice = 'minePrivate' | 'mineGeneral' | 'others';

export const CHOICES: { key: NotesChoice; label: string; param: string }[] = [
  { key: 'minePrivate', label: 'My private notes', param: 'mine_private' },
  { key: 'mineGeneral', label: 'My general notes', param: 'mine_general' },
  { key: 'others', label: "Other people's general notes", param: 'others' }
];

/** Which choices have any notes in them: the layers as loaded, with your
 * own as you've changed them (`edits`, keyed "page:visibility"). */
export function choicesWithNotes(layers: Layer[], edits: Record<string, History>): Set<NotesChoice> {
  const found = new Set<NotesChoice>();
  const ownKind = (visibility: string): NotesChoice => (visibility === 'private' ? 'minePrivate' : 'mineGeneral');
  for (const layer of layers) {
    if (!layer.mine) {
      if (layer.strokes.length) found.add('others');
    } else if (!(`${layer.page_number}:${layer.visibility}` in edits) && layer.strokes.length) {
      found.add(ownKind(layer.visibility));
    }
  }
  for (const [at, edited] of Object.entries(edits)) {
    if (edited.present.length) found.add(ownKind(at.split(':')[1]));
  }
  return found;
}

export function exportUrl(partId: string, chosen: Set<NotesChoice>): string {
  const query = CHOICES.filter(({ key }) => chosen.has(key))
    .map(({ param }) => `${param}=true`)
    .join('&');
  return `/api/v1/parts/${partId}/export${query ? `?${query}` : ''}`;
}

/** The file name from a Content-Disposition header: the UTF-8 name if
 * given (RFC 5987), else the plain one, else `fallback`. */
export function downloadName(header: string | null, fallback: string): string {
  if (!header) return fallback;
  const encoded = /filename\*=UTF-8''([^;]+)/i.exec(header);
  if (encoded) {
    try {
      return decodeURIComponent(encoded[1].trim());
    } catch {
      // A malformed name: fall through to the plain one.
    }
  }
  const plain = /filename="([^"]*)"/i.exec(header);
  return plain?.[1] || fallback;
}
