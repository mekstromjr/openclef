<script lang="ts">
  import { goto } from '$app/navigation';
  import { page } from '$app/state';
  import { api, type ArrangementList } from '$lib/api';
  import ArrangementCard from '$lib/components/library/ArrangementCard.svelte';
  import FacetSidebar from '$lib/components/library/FacetSidebar.svelte';
  import { activeFilters, FACET_NAMES } from '$lib/library/filters';
  import { initialLayout, LAYOUT_KEY, type Layout } from '$lib/library/layout';
  import UploadDialog from '$lib/components/library/UploadDialog.svelte';
  import Icon from '$lib/components/Icon.svelte';

  const PAGE_SIZE = 24;

  let result = $state<ArrangementList | null>(null);
  let error = $state<string | null>(null);
  let loading = $state(true);
  let uploadOpen = $state(false);
  let layout = $state<Layout>(initialLayout(storedLayout(), window.innerWidth));
  let filtersDialog = $state<HTMLDialogElement>();
  let searchText = $state(page.url.searchParams.get('q') ?? '');

  // Everything the list shows comes from the URL, so a filtered view can be
  // bookmarked or shared and the back button undoes a filter.
  const params = $derived(page.url.searchParams);
  const pageNumber = $derived(Math.max(1, Number(params.get('page')) || 1));
  // "Added by me" (openclef#85): the library is shared; this narrows it to
  // the pieces you added.
  const onlyMine = $derived(params.get('scope') === 'mine');
  // Pieces with a MusicBrainz suggestion waiting (openclef#42): reached from
  // the notification after a multi-file upload.
  const onlySuggested = $derived(params.get('suggested') === 'true');
  const filtered = $derived(
    Boolean(params.get('q')) || onlyMine || onlySuggested || FACET_NAMES.some((name) => params.has(name))
  );
  const pages = $derived(result ? Math.max(1, Math.ceil(result.total / PAGE_SIZE)) : 1);
  const activeFilterCount = $derived(activeFilters(params).length);

  function storedLayout(): string | null {
    try {
      return localStorage.getItem(LAYOUT_KEY);
    } catch {
      return null;
    }
  }

  function chooseLayout(next: Layout) {
    layout = next;
    try {
      localStorage.setItem(LAYOUT_KEY, next);
    } catch {
      // Private browsing: the choice lasts for this visit.
    }
  }

  // The phone filter drawer (openclef#44). The page behind it mustn't
  // scroll while it's open: iOS Safari scrolls it anyway without this.
  function openFilters() {
    filtersDialog?.showModal();
    document.documentElement.style.overflow = 'hidden';
  }

  function filtersClosed() {
    document.documentElement.style.overflow = '';
  }

  // Leaving the page with the drawer open mustn't leave scrolling off.
  $effect(() => filtersClosed);

  let pollTimer: ReturnType<typeof setTimeout> | undefined;
  let pollsLeft = 0;
  // Typing in the search box loads again every 250 ms: only the newest
  // load may show its answer, or a slow older search would replace the
  // results of a newer one (openclef#101).
  let loads = 0;

  async function load(search: URLSearchParams, poll = false) {
    clearTimeout(pollTimer);
    const mine = ++loads;
    if (!poll) {
      loading = true;
      pollsLeft = 10;
    }
    const query = new URLSearchParams(search);
    query.set('page_size', String(PAGE_SIZE));
    try {
      const answer = await api.get<ArrangementList>(`/api/v1/arrangements?${query}`);
      if (mine !== loads) return;
      result = answer;
      error = null;
    } catch (e) {
      if (mine !== loads) return;
      error = e instanceof Error ? e.message : String(e);
    } finally {
      if (mine === loads) loading = false;
    }
    // New uploads get their cover from the worker a moment later: check back.
    const waitingForCovers = result?.items.some((i) => i.cover_part_id && !i.cover_thumbnail_ready);
    if (waitingForCovers && pollsLeft-- > 0) {
      pollTimer = setTimeout(() => load(search, true), 3000);
    }
  }

  $effect(() => {
    void load(params);
    return () => clearTimeout(pollTimer);
  });

  function navigate(next: URLSearchParams) {
    const qs = next.toString();
    goto(qs ? `?${qs}` : '/', { replaceState: true, keepFocus: true, noScroll: true });
  }

  let searchTimer: ReturnType<typeof setTimeout> | undefined;
  function onSearchInput() {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(() => {
      const next = new URLSearchParams(params);
      const q = searchText.trim();
      if (q) next.set('q', q);
      else next.delete('q');
      next.delete('page');
      navigate(next);
    }, 250);
  }

  function clearFilters() {
    searchText = '';
    navigate(new URLSearchParams());
  }

  function toggleOnlyMine() {
    const next = new URLSearchParams(params);
    if (onlyMine) next.delete('scope');
    else next.set('scope', 'mine');
    next.delete('page');
    navigate(next);
  }

  function showAllPieces() {
    const next = new URLSearchParams(params);
    next.delete('suggested');
    next.delete('page');
    navigate(next);
  }

  function goToPage(n: number) {
    const next = new URLSearchParams(params);
    if (n > 1) next.set('page', String(n));
    else next.delete('page');
    navigate(next);
    window.scrollTo({ top: 0 });
  }
</script>

<svelte:head><title>Library · OpenClef</title></svelte:head>

<div class="max-w-7xl mx-auto px-4 sm:px-6 py-6 space-y-6">
  <div class="flex flex-wrap items-center gap-3">
    <input
      type="search"
      bind:value={searchText}
      oninput={onSearchInput}
      placeholder="Search music"
      aria-label="Search the library"
      class="flex-1 min-w-[14rem] px-4 py-2 max-md:min-h-11 rounded-lg bg-clef-graphite-700/60 border border-clef-graphite-500 focus:border-clef-claret focus:outline-none"
    />
    <button
      type="button"
      onclick={toggleOnlyMine}
      aria-pressed={onlyMine}
      class="px-3 py-2 max-md:min-h-11 rounded-lg border text-sm {onlyMine
        ? 'border-clef-claret bg-clef-graphite-700'
        : 'border-clef-graphite-500'}"
    >
      Added by me
    </button>
    {#if onlySuggested}
      <button
        type="button"
        onclick={showAllPieces}
        aria-pressed="true"
        title="Show every piece"
        class="px-3 py-2 max-md:min-h-11 rounded-lg border border-clef-claret bg-clef-graphite-700 text-sm"
        data-testid="only-suggested"
      >
        MusicBrainz suggestions ✕
      </button>
    {/if}
    <div
      class="flex rounded-lg border border-clef-graphite-500 overflow-hidden text-sm"
      role="group"
      aria-label="Layout"
    >
      <button
        type="button"
        onclick={() => chooseLayout('grid')}
        aria-pressed={layout === 'grid'}
        class="px-3 py-2 max-md:min-h-11 {layout === 'grid' ? 'bg-clef-graphite-700' : ''}"
      >
        Grid
      </button>
      <button
        type="button"
        onclick={() => chooseLayout('list')}
        aria-pressed={layout === 'list'}
        class="px-3 py-2 max-md:min-h-11 {layout === 'list' ? 'bg-clef-graphite-700' : ''}"
      >
        List
      </button>
    </div>
    <button
      type="button"
      onclick={() => (uploadOpen = true)}
      class="px-4 py-2 max-md:min-h-11 rounded-lg bg-clef-claret text-clef-ivory font-medium hover:bg-clef-claret/90"
    >
      Add music
    </button>
  </div>

  {#if error}
    <p class="text-clef-claret text-sm">Couldn't load the library: {error}</p>
  {:else if result && result.total === 0 && !filtered}
    <div class="py-24 text-center space-y-4">
      <p class="text-5xl text-clef-stone-600" aria-hidden="true">𝄞</p>
      <h1 class="text-2xl font-serif">The library is empty</h1>
      <p class="text-clef-stone-300/70">Add a PDF to start it. Everyone on this server shares one library.</p>
      <button
        type="button"
        onclick={() => (uploadOpen = true)}
        class="px-4 py-2 rounded-lg bg-clef-claret text-clef-ivory font-medium hover:bg-clef-claret/90"
      >
        Add music
      </button>
    </div>
  {:else if result}
    <div class="grid grid-cols-1 md:grid-cols-[13rem_1fr] gap-6">
      <!-- Phones: filters open in a drawer over the pieces, so choosing one
           doesn't push the results off the screen (openclef#44). -->
      <button
        type="button"
        onclick={openFilters}
        class="md:hidden min-h-11 rounded-lg border px-3 text-left text-sm {activeFilterCount
          ? 'border-clef-claret text-clef-ivory'
          : 'border-clef-graphite-500 text-clef-stone-300'}"
        data-testid="open-filters"
      >
        Filters{activeFilterCount ? ` (${activeFilterCount})` : ''}
      </button>
      <dialog
        bind:this={filtersDialog}
        onclose={filtersClosed}
        aria-label="Filters"
        class="md:hidden m-0 ml-auto h-dvh max-h-none w-[min(22rem,88vw)] border-l border-clef-graphite-500 bg-clef-charcoal p-0 text-clef-stone-100 backdrop:bg-black/70"
        data-testid="filter-drawer"
      >
        <div class="flex h-full flex-col">
          <header class="flex items-center justify-between border-b border-clef-graphite-500 px-4 py-1">
            <h2 class="font-medium">Filters</h2>
            <button
              type="button"
              onclick={() => filtersDialog?.close()}
              class="-mr-2 flex h-11 w-11 items-center justify-center rounded text-clef-stone-300 hover:text-clef-ivory"
              aria-label="Close filters"
            >
              <Icon name="close" class="h-5 w-5" />
            </button>
          </header>
          <div class="flex-1 overflow-y-auto overscroll-contain px-4 py-3">
            <FacetSidebar facets={result.facets} {params} onNavigate={navigate} idPrefix="filters-phone" />
          </div>
          <footer class="border-t border-clef-graphite-500 p-3 pb-[max(0.75rem,env(safe-area-inset-bottom))]">
            <button
              type="button"
              onclick={() => filtersDialog?.close()}
              class="min-h-11 w-full rounded-lg bg-clef-claret font-medium text-clef-ivory"
              data-testid="show-results"
            >
              Show {result.total}
              {result.total === 1 ? 'piece' : 'pieces'}
            </button>
          </footer>
        </div>
      </dialog>
      <aside class="hidden md:block md:sticky md:top-4 md:self-start">
        <FacetSidebar facets={result.facets} {params} onNavigate={navigate} idPrefix="filters-wide" />
      </aside>

      <section aria-live="polite" class="space-y-4 {loading ? 'opacity-60' : ''}">
        <div class="flex items-center justify-between text-sm text-clef-stone-300/70">
          <span>{result.total} {result.total === 1 ? 'piece' : 'pieces'}</span>
          {#if filtered}
            <button type="button" onclick={clearFilters} class="max-md:min-h-11 hover:text-clef-ivory">
              Clear search and filters
            </button>
          {/if}
        </div>

        {#if result.items.length === 0}
          <div class="py-16 text-center space-y-3">
            <p class="text-clef-stone-300">Nothing matches.</p>
            <button type="button" onclick={() => (uploadOpen = true)} class="text-clef-claret hover:underline">
              Add an arrangement
            </button>
          </div>
        {:else if layout === 'grid'}
          <div class="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-4 gap-4">
            {#each result.items as item (item.id)}<ArrangementCard {item} />{/each}
          </div>
        {:else}
          <div class="space-y-2">
            {#each result.items as item (item.id)}<ArrangementCard {item} layout="list" />{/each}
          </div>
        {/if}

        {#if pages > 1}
          <nav class="flex items-center justify-center gap-4 pt-2 text-sm" aria-label="Pages">
            <button
              type="button"
              disabled={pageNumber <= 1}
              onclick={() => goToPage(pageNumber - 1)}
              class="px-3 py-1 max-md:min-h-11 rounded border border-clef-graphite-500 disabled:opacity-40"
            >
              Previous
            </button>
            <span class="text-clef-stone-300/70">Page {pageNumber} of {pages}</span>
            <button
              type="button"
              disabled={pageNumber >= pages}
              onclick={() => goToPage(pageNumber + 1)}
              class="px-3 py-1 max-md:min-h-11 rounded border border-clef-graphite-500 disabled:opacity-40"
            >
              Next
            </button>
          </nav>
        {/if}
      </section>
    </div>
  {:else}
    <p class="text-clef-stone-300/70 text-sm">Loading…</p>
  {/if}
</div>

<UploadDialog
  bind:open={uploadOpen}
  knownInstruments={result?.facets.instrument.map((f) => f.value) ?? []}
  onUploaded={() => load(params)}
/>
