<script lang="ts">
  /**
   * The library's filter panel (openclef#78). Chosen filters show as chips
   * at the top. Each section folds away (remembered on this device) and
   * shows its first few values with "Show all". The box at the bottom
   * finds any filter value (a tag, composer, key...) even when its
   * section is folded or cut short.
   */
  import { api, formatKey, type FacetCount, type FacetName } from '$lib/api';
  import Icon from '$lib/components/Icon.svelte';
  import { untrack } from 'svelte';
  import {
    activeFilters,
    FOLDED_KEY,
    parseFolded,
    PREVIEW,
    REPEATING,
    SECTIONS,
    sectionLabel,
    serializeFolded,
    shownValues,
    toggled,
    withoutFilters
  } from '$lib/library/filters';

  type Match = FacetCount & { facet: FacetName };

  let {
    facets,
    params,
    onNavigate,
    idPrefix
  }: {
    facets: Record<FacetName, FacetCount[]> | null;
    params: URLSearchParams;
    onNavigate: (next: URLSearchParams) => void;
    /** Two panels can be on the page (phone and wide layouts). */
    idPrefix: string;
  } = $props();

  // The listing cuts each facet here; past it, "Show all" asks the server.
  const LISTING_LIMIT = 30;

  let folded = $state(parseFolded(typeof localStorage === 'undefined' ? null : localStorage.getItem(FOLDED_KEY)));
  let expanded = $state<Set<FacetName>>(new Set());
  let fullLists = $state<Partial<Record<FacetName, FacetCount[]>>>({});
  let findText = $state('');
  let found = $state<Match[]>([]);
  let finding = $state(false);
  let findTimer: ReturnType<typeof setTimeout> | undefined;
  let findRun = 0;

  const chosen = $derived(activeFilters(params));

  /** The current filters as a query for the facet search, without paging. */
  function filterQuery(): URLSearchParams {
    const query = new URLSearchParams(params);
    query.delete('page');
    query.delete('sort');
    return query;
  }

  // A new filter or search changes every count: fetch the full lists of
  // expanded sections again (the listing's own list may now miss values,
  // even the one just chosen) and look the search box up again.
  $effect(() => {
    void params.toString();
    untrack(() => {
      fullLists = {};
      for (const name of expanded) void fetchFull(name);
      if (findText.trim()) find();
    });
  });

  function display(name: FacetName, value: string): string {
    if (name === 'difficulty') return '★'.repeat(Number(value));
    return name === 'key' ? formatKey(value) : value;
  }

  function isActive(name: FacetName, value: string): boolean {
    return params.getAll(name).includes(value);
  }

  function toggle(name: FacetName, value: string) {
    onNavigate(toggled(params, name, value));
  }

  function fold(name: FacetName) {
    const next = new Set(folded);
    if (next.has(name)) next.delete(name);
    else next.add(name);
    folded = next;
    try {
      localStorage.setItem(FOLDED_KEY, serializeFolded(next));
    } catch {
      // Private browsing: folding still works for this visit.
    }
  }

  // One counter per facet, so an older answer can't replace a newer one.
  const fullRuns: Partial<Record<FacetName, number>> = {};

  async function fetchFull(name: FacetName) {
    const run = (fullRuns[name] = (fullRuns[name] ?? 0) + 1);
    const query = filterQuery();
    query.set('facet', name);
    query.set('limit', '200');
    try {
      const rows = await api.get<Match[]>(`/api/v1/arrangements/facets?${query}`);
      if (run === fullRuns[name] && expanded.has(name)) fullLists = { ...fullLists, [name]: rows };
    } catch {
      // Keep the listing's first 30; better than nothing.
    }
  }

  function showAll(name: FacetName, entries: FacetCount[]) {
    expanded = new Set([...expanded, name]);
    if (entries.length >= LISTING_LIMIT) void fetchFull(name);
  }

  function showFewer(name: FacetName) {
    const next = new Set(expanded);
    next.delete(name);
    expanded = next;
    const { [name]: _dropped, ...rest } = fullLists;
    fullLists = rest;
  }

  function find() {
    clearTimeout(findTimer);
    const text = findText.trim();
    if (!text) {
      found = [];
      finding = false;
      return;
    }
    finding = true;
    findTimer = setTimeout(async () => {
      const run = ++findRun;
      const query = filterQuery();
      query.set('match', text);
      query.set('limit', '12');
      try {
        const rows = await api.get<Match[]>(`/api/v1/arrangements/facets?${query}`);
        if (run === findRun) found = rows;
      } catch {
        if (run === findRun) found = [];
      } finally {
        if (run === findRun) finding = false;
      }
    }, 200);
  }

  function pick(match: Match) {
    toggle(match.facet, match.value);
    findText = '';
    found = [];
  }
</script>

<nav aria-label="Filters" class="space-y-4 text-sm" data-testid="filter-panel">
  {#if chosen.length}
    <div class="space-y-2" data-testid="active-filters">
      <ul class="flex flex-wrap gap-1.5" aria-label="Chosen filters">
        {#each chosen as filter (`${filter.name}:${filter.value}`)}
          <li>
            <button
              type="button"
              onclick={() => toggle(filter.name, filter.value)}
              class="flex items-center gap-1 rounded-full bg-clef-claret/20 pl-2.5 pr-1.5 py-0.5 max-md:min-h-11 text-xs text-clef-ivory hover:bg-clef-claret/30"
              aria-label="Remove filter {sectionLabel(filter.name)}: {display(filter.name, filter.value)}"
            >
              <span class="text-clef-stone-300/80">{sectionLabel(filter.name)}:</span>
              <span class={filter.name === 'difficulty' ? 'text-clef-gold' : ''}>
                {display(filter.name, filter.value)}
              </span>
              <Icon name="close" class="h-3 w-3" />
            </button>
          </li>
        {/each}
      </ul>
      <button
        type="button"
        onclick={() => onNavigate(withoutFilters(params))}
        class="max-md:min-h-11 text-xs text-clef-stone-300/70 hover:text-clef-ivory"
      >
        Clear all filters
      </button>
    </div>
  {/if}

  {#each SECTIONS as section (section.name)}
    {const entries = $derived(fullLists[section.name] ?? facets?.[section.name] ?? [])}
    {const open = $derived(!folded.has(section.name))}
    {const all = $derived(expanded.has(section.name))}
    {const shown = $derived(shownValues(entries, params.getAll(section.name), all))}
    {const more = $derived(entries.length - shown.length)}
    {#if entries.length}
      <section data-facet={section.name}>
        <h2>
          <button
            type="button"
            onclick={() => fold(section.name)}
            aria-expanded={open}
            aria-controls="{idPrefix}-{section.name}"
            class="w-full flex items-center justify-between gap-2 py-1 max-md:min-h-11 text-xs uppercase tracking-wider text-clef-stone-300/60 hover:text-clef-stone-100"
          >
            <span>
              {section.label}
              {#if REPEATING.includes(section.name) && params.getAll(section.name).length > 1}
                <span class="normal-case tracking-normal">({section.name === 'composer' ? 'any of' : 'all of'})</span>
              {/if}
            </span>
            <svg
              viewBox="0 0 24 24"
              class="h-3.5 w-3.5 transition-transform {open ? 'rotate-90' : ''}"
              fill="none"
              stroke="currentColor"
              stroke-width="2"
              aria-hidden="true"
            >
              <path d="m9 6 6 6-6 6" stroke-linecap="round" stroke-linejoin="round" />
            </svg>
          </button>
        </h2>
        {#if open}
          <ul id="{idPrefix}-{section.name}" class="space-y-0.5 mt-1">
            {#each shown as entry (entry.value)}
              {const active = $derived(isActive(section.name, entry.value))}
              <li>
                <button
                  type="button"
                  onclick={() => toggle(section.name, entry.value)}
                  aria-pressed={active}
                  class="w-full flex items-center justify-between gap-2 px-2 py-1 max-md:min-h-11 rounded text-left hover:bg-clef-graphite-700 {active
                    ? 'bg-clef-claret/20 text-clef-ivory'
                    : 'text-clef-stone-300'}"
                >
                  <span class="truncate {section.name === 'difficulty' ? 'text-clef-gold' : ''}">
                    {display(section.name, entry.value)}
                  </span>
                  <span class="text-xs tabular-nums text-clef-stone-300/60">{entry.count}</span>
                </button>
              </li>
            {/each}
          </ul>
          {#if more > 0 || (!all && entries.length >= LISTING_LIMIT)}
            <button
              type="button"
              onclick={() => showAll(section.name, entries)}
              class="mt-1 px-2 max-md:min-h-11 text-xs text-clef-stone-300/70 hover:text-clef-ivory"
            >
              Show all{more > 0 && entries.length < LISTING_LIMIT ? ` (${entries.length})` : ''}
            </button>
          {:else if all && entries.length > PREVIEW}
            <button
              type="button"
              onclick={() => showFewer(section.name)}
              class="mt-1 px-2 max-md:min-h-11 text-xs text-clef-stone-300/70 hover:text-clef-ivory"
            >
              Show fewer
            </button>
          {/if}
        {/if}
      </section>
    {/if}
  {/each}

  <div class="pt-2 border-t border-clef-graphite-500 space-y-1.5">
    <label for="{idPrefix}-find" class="text-xs uppercase tracking-wider text-clef-stone-300/60">Find a filter</label>
    <input
      id="{idPrefix}-find"
      type="search"
      bind:value={findText}
      oninput={find}
      placeholder="Tag, composer, key…"
      autocomplete="off"
      class="w-full px-2.5 py-1.5 max-md:min-h-11 rounded bg-clef-graphite-700/60 border border-clef-graphite-500 focus:border-clef-claret focus:outline-none"
      data-testid="filter-find"
    />
    {#if findText.trim()}
      {#if found.length}
        <ul class="space-y-0.5" aria-label="Matching filters" data-testid="filter-matches">
          {#each found as match (`${match.facet}:${match.value}`)}
            {const active = $derived(isActive(match.facet, match.value))}
            <li>
              <button
                type="button"
                onclick={() => pick(match)}
                aria-pressed={active}
                class="w-full flex items-center justify-between gap-2 px-2 py-1 max-md:min-h-11 rounded text-left hover:bg-clef-graphite-700 {active
                  ? 'bg-clef-claret/20 text-clef-ivory'
                  : 'text-clef-stone-300'}"
              >
                <span class="min-w-0 truncate">
                  <span class="text-clef-stone-300/60">{sectionLabel(match.facet)}:</span>
                  {display(match.facet, match.value)}
                </span>
                <span class="text-xs tabular-nums text-clef-stone-300/60">{match.count}</span>
              </button>
            </li>
          {/each}
        </ul>
      {:else if !finding}
        <p class="px-2 text-xs text-clef-stone-300/60">No filter matches.</p>
      {/if}
    {/if}
  </div>
</nav>
