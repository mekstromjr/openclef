/**
 * Pencil markings over a score (openclef#59): the rules, apart from the DOM
 * so they can be tested. Strokes are kept in page units (PDF points at
 * scale 1, the page's own coordinates), so they land in the same place at
 * any screen size, in fullscreen and in the overlay.
 *
 * The server validates the same shapes (backend schemas/annotations.py, Stroke).
 */

export type Tool = 'pen' | 'highlighter';
export type Color = 'black' | 'red' | 'blue' | 'green' | 'yellow' | 'pink';
export type Visibility = 'private' | 'general';

export interface Stroke {
  tool: Tool;
  color: Color;
  /** In page units. */
  width: number;
  /** x, y pairs in page units: [x0, y0, x1, y1, ...]. */
  points: number[];
}

export interface PageSize {
  width: number;
  height: number;
}

/** What each colour draws as. Highlighters are drawn see-through. */
export const COLORS: Record<Color, string> = {
  black: '#1a1a1a',
  red: '#c0262d',
  blue: '#1f5fbf',
  green: '#1e8a4c',
  yellow: '#f2c200',
  pink: '#e0569b'
};

export const PEN_COLORS: Color[] = ['black', 'red', 'blue', 'green'];
export const HIGHLIGHTER_COLORS: Color[] = ['yellow', 'green', 'pink', 'blue'];

/** Widths in page units. A letter-size page is 612 wide: a pen line is
 * about a pencil's, a highlighter about a staff space and a half. */
export const WIDTHS: Record<Tool, number> = { pen: 1.6, highlighter: 12 };

/** Same limits as the server (ANNOTATION_MAX_POINTS_PER_STROKE). */
export const MAX_POINTS_PER_STROKE = 4_800;

/** A pointer position in page units, from its position on the drawn page
 * (`box` is the page's box on screen). Rounded to a tenth of a unit, far
 * finer than a stylus, and kept on the page. */
export function toPage(
  clientX: number,
  clientY: number,
  box: DOMRectReadOnly | DOMRect,
  page: PageSize
): [number, number] {
  const x = ((clientX - box.left) / box.width) * page.width;
  const y = ((clientY - box.top) / box.height) * page.height;
  const clamp = (value: number, max: number) => Math.round(Math.min(Math.max(value, 0), max) * 10) / 10;
  return [clamp(x, page.width), clamp(y, page.height)];
}

function distanceToSegment(px: number, py: number, ax: number, ay: number, bx: number, by: number): number {
  const dx = bx - ax;
  const dy = by - ay;
  const length = dx * dx + dy * dy;
  const t = length === 0 ? 0 : Math.max(0, Math.min(1, ((px - ax) * dx + (py - ay) * dy) / length));
  return Math.hypot(px - (ax + t * dx), py - (ay + t * dy));
}

/** Thin a stroke's points (Ramer-Douglas-Peucker): drop points that lie
 * within `tolerance` page units of the line through their neighbours. A
 * stylus reports far more points than a line needs. */
export function simplify(points: number[], tolerance = 0.3): number[] {
  const count = points.length / 2;
  if (count <= 2) return points.slice();
  const keep = new Array<boolean>(count).fill(false);
  keep[0] = keep[count - 1] = true;
  const stack: [number, number][] = [[0, count - 1]];
  while (stack.length) {
    const [first, last] = stack.pop()!;
    let farthest = -1;
    let distance = tolerance;
    for (let index = first + 1; index < last; index++) {
      const d = distanceToSegment(
        points[2 * index],
        points[2 * index + 1],
        points[2 * first],
        points[2 * first + 1],
        points[2 * last],
        points[2 * last + 1]
      );
      if (d > distance) {
        distance = d;
        farthest = index;
      }
    }
    if (farthest >= 0) {
      keep[farthest] = true;
      stack.push([first, farthest], [farthest, last]);
    }
  }
  return points.filter((_, index) => keep[Math.floor(index / 2)]);
}

/** Finish a stroke: thin it, and make a single tap a visible dot. Returns
 * null when there is nothing to keep. */
export function finished(stroke: Stroke): Stroke | null {
  if (stroke.points.length < 2) return null;
  let points = simplify(stroke.points);
  if (points.length === 2) points = [points[0], points[1], points[0], points[1]];
  if (points.length > MAX_POINTS_PER_STROKE * 2) points = points.slice(0, MAX_POINTS_PER_STROKE * 2);
  return { ...stroke, points };
}

/** SVG path data, smoothed through the midpoints of each segment. */
export function pathData(points: number[]): string {
  const count = points.length / 2;
  if (count === 0) return '';
  const at = (index: number) => `${points[2 * index]} ${points[2 * index + 1]}`;
  if (count <= 2) return `M${at(0)} L${at(count - 1)}`;
  let path = `M${at(0)}`;
  for (let index = 1; index < count - 1; index++) {
    const midX = (points[2 * index] + points[2 * index + 2]) / 2;
    const midY = (points[2 * index + 1] + points[2 * index + 3]) / 2;
    path += ` Q${at(index)} ${midX} ${midY}`;
  }
  return `${path} L${at(count - 1)}`;
}

/** Whether the eraser at (x, y), `radius` page units across, touches a
 * stroke. */
export function touches(stroke: Stroke, x: number, y: number, radius: number): boolean {
  const reach = radius + stroke.width / 2;
  const { points } = stroke;
  if (points.length === 2) return Math.hypot(x - points[0], y - points[1]) <= reach;
  for (let index = 0; index + 3 < points.length; index += 2) {
    if (distanceToSegment(x, y, points[index], points[index + 1], points[index + 2], points[index + 3]) <= reach)
      return true;
  }
  return false;
}

/** The eraser removes whole strokes: the ones it touches. */
export function erase(strokes: Stroke[], x: number, y: number, radius: number): Stroke[] {
  const kept = strokes.filter((stroke) => !touches(stroke, x, y, radius));
  return kept.length === strokes.length ? strokes : kept;
}

/** Undo and redo for one layer, as snapshots of its strokes. */
export interface History {
  past: Stroke[][];
  present: Stroke[];
  future: Stroke[][];
}

/** Undo reaches back this many changes on a page. */
export const UNDO_LIMIT = 100;

export function history(present: Stroke[]): History {
  return { past: [], present, future: [] };
}

export function changed(state: History, next: Stroke[]): History {
  if (next === state.present) return state;
  return { past: [...state.past, state.present].slice(-UNDO_LIMIT), present: next, future: [] };
}

export function undo(state: History): History {
  if (!state.past.length) return state;
  return {
    past: state.past.slice(0, -1),
    present: state.past[state.past.length - 1],
    future: [state.present, ...state.future]
  };
}

export function redo(state: History): History {
  if (!state.future.length) return state;
  return { past: [...state.past, state.present], present: state.future[0], future: state.future.slice(1) };
}

const same = (a: Stroke, b: Stroke) => JSON.stringify(a) === JSON.stringify(b);

/**
 * Another device saved this layer since this one last did. Keep both:
 * the server's strokes, minus the ones erased here, plus the ones drawn
 * here. `base` is what this device last saved or loaded, `local` what it
 * has now, `server` what the server has now.
 *
 * A save can reach the server and its answer be lost (a dropped
 * connection, a timeout): then the server already has what was drawn
 * here, and it isn't added twice.
 */
export function rebased(base: Stroke[], local: Stroke[], server: Stroke[]): Stroke[] {
  const added = local.filter(
    (stroke) => !base.some((old) => same(old, stroke)) && !server.some((there) => same(there, stroke))
  );
  const erased = base.filter((stroke) => !local.some((now) => same(now, stroke)));
  return [...server.filter((stroke) => !erased.some((gone) => same(gone, stroke))), ...added];
}
