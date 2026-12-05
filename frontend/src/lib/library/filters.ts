/**
 * Rules for the library's filter panel (openclef#78): which facets
 * repeat, what a click does to the URL, which values a folded-down
 * section shows, and remembering folded sections on this device.
 */
import type { FacetCount, FacetName } from '$lib/api';

export const SECTIONS: { name: FacetName; label: string }[] = [
  { name: 'tag', label: 'Tags' },
  { name: 'instrument', label: 'Instrument' },
  { name: 'composer', label: 'Composer' },
  { name: 'key', label: 'Key' },
  { name: 'period', label: 'Period' },
  { name: 'difficulty', label: 'Difficulty' }
];

export const FACET_NAMES: FacetName[] = SECTIONS.map((section) => section.name);

/** Facets that take several values. Instruments and tags mean "has all
 * of these", composers "by any of these". The rest hold one value. */
export const REPEATING: readonly FacetName[] = ['instrument', 'tag', 'composer'];

export function sectionLabel(name: FacetName): string {
  return SECTIONS.find((section) => section.name === name)?.label ?? name;
}

/** The URL's query after clicking `value` in facet `name`: on if off,
 * off if on, and back to the first page of results. */
export function toggled(params: URLSearchParams, name: FacetName, value: string): URLSearchParams {
  const next = new URLSearchParams(params);
  const current = next.getAll(name);
  next.delete(name);
  if (REPEATING.includes(name)) {
    const values = current.includes(value) ? current.filter((v) => v !== value) : [...current, value];
    values.forEach((v) => next.append(name, v));
  } else if (!current.includes(value)) {
    next.set(name, value);
  }
  next.delete('page');
  return next;
}

/** Every chosen filter value, in panel order. */
export function activeFilters(params: URLSearchParams): { name: FacetName; value: string }[] {
  return FACET_NAMES.flatMap((name) => params.getAll(name).map((value) => ({ name, value })));
}

/** The query with every facet filter removed; search, scope and the
 * sharer or group page stay. */
export function withoutFilters(params: URLSearchParams): URLSearchParams {
  const next = new URLSearchParams(params);
  FACET_NAMES.forEach((name) => next.delete(name));
  next.delete('page');
  return next;
}

/** How many values a section shows before "Show all". */
export const PREVIEW = 6;

/**
 * The values a section shows: all of them when expanded, otherwise the
 * first PREVIEW plus any chosen value further down (a chosen filter is
 * always visible so it can be turned off).
 */
export function shownValues(
  entries: readonly FacetCount[],
  chosen: readonly string[],
  expanded: boolean
): FacetCount[] {
  if (expanded) return [...entries];
  const first = entries.slice(0, PREVIEW);
  const later = entries.slice(PREVIEW).filter((entry) => chosen.includes(entry.value));
  return [...first, ...later];
}

/** Folded sections are remembered per device under this key. */
export const FOLDED_KEY = 'openclef.filterSections';

export function parseFolded(raw: string | null): Set<FacetName> {
  try {
    const value: unknown = JSON.parse(raw ?? '[]');
    if (!Array.isArray(value)) return new Set();
    return new Set(value.filter((name): name is FacetName => FACET_NAMES.includes(name as FacetName)));
  } catch {
    return new Set();
  }
}

export function serializeFolded(folded: ReadonlySet<FacetName>): string {
  return JSON.stringify(FACET_NAMES.filter((name) => folded.has(name)));
}
