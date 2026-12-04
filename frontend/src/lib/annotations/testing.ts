/** Helpers for the notes' tests. */
import type { KeyValue } from './pending';
import type { Stroke } from './strokes';

export function memoryStorage(): KeyValue & { map: Map<string, string> } {
  const map = new Map<string, string>();
  return {
    map,
    get length() {
      return map.size;
    },
    key: (index: number) => [...map.keys()][index] ?? null,
    getItem: (name: string) => map.get(name) ?? null,
    setItem: (name: string, value: string) => void map.set(name, value),
    removeItem: (name: string) => void map.delete(name)
  };
}

export const stroke = (x: number): Stroke => ({ tool: 'pen', color: 'black', width: 1.6, points: [x, 0, x, 10] });
