/**
 * Tag rules for the tag input (openclef#77). The server treats tags
 * without regard to case ("Hymns" and "hymns" are one tag) and keeps the
 * first spelling, so the input does the same before anything is sent.
 */

/** A tag as the server will store it: trimmed, inner spaces collapsed. */
export function cleanTag(name: string): string {
  return name.replace(/\s+/g, ' ').trim();
}

/** The server's limit on a tag's length. */
export const TAG_MAX_LENGTH = 64;

function same(a: string, b: string): boolean {
  return a.toLocaleLowerCase() === b.toLocaleLowerCase();
}

/** `tags` with `name` added at the end, unless it's blank or already there. */
export function addTag(tags: readonly string[], name: string): string[] {
  const clean = cleanTag(name).slice(0, TAG_MAX_LENGTH);
  if (!clean || tags.some((tag) => same(tag, clean))) return [...tags];
  return [...tags, clean];
}

/** `tags` without `name` (any spelling). */
export function removeTag(tags: readonly string[], name: string): string[] {
  return tags.filter((tag) => !same(tag, name));
}

/**
 * Typing a comma finishes a tag. Returns the finished tags and what is
 * still being typed after the last comma.
 */
export function splitTyped(text: string): { done: string[]; rest: string } {
  const pieces = text.split(',');
  const rest = pieces.pop() ?? '';
  return { done: pieces.map(cleanTag).filter(Boolean), rest };
}

/** Suggestions worth showing: not already chosen, at most `limit`. */
export function freshSuggestions(suggestions: readonly string[], chosen: readonly string[], limit = 8): string[] {
  return suggestions.filter((name) => !chosen.some((tag) => same(tag, name))).slice(0, limit);
}
