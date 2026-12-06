/**
 * Grid or list for the library (openclef#44). A phone starts on the list,
 * where titles and composers fit; anything wider starts on the grid. Once
 * you pick one on this device, that choice wins at any width.
 */
export type Layout = 'grid' | 'list';

export const LAYOUT_KEY = 'openclef.libraryLayout';

/** Below this width (Tailwind's `sm`) two grid columns cut titles short. */
export const PHONE_MAX_WIDTH = 640;

export function initialLayout(saved: string | null, width: number): Layout {
  if (saved === 'grid' || saved === 'list') return saved;
  return width < PHONE_MAX_WIDTH ? 'list' : 'grid';
}
