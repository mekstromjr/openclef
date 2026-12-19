<script lang="ts">
  // Finding a piece's details on MusicBrainz (openclef#42). Searches as
  // soon as it opens; one clear match shows its details straight away
  // (one more click to use them), otherwise a short list to pick from.
  // 1-9 pick a candidate, n is "none of these".
  import { onMount } from 'svelte';
  import { api } from '$lib/api';
  import {
    candidateLine,
    changes,
    defaultPicks,
    lookupError,
    pickKey,
    searchParams,
    type Candidate,
    type CandidateList,
    type Field,
    type FieldValue,
    type WorkProposal
  } from '$lib/lookup/lookup';

  let {
    query,
    current,
    origins = {},
    applyLabel = 'Use these details',
    saved = null,
    onApply,
    onClose,
    onNone = () => onClose('Nothing filled in.')
  }: {
    query: { title: string; composer: string[]; arranger?: string[]; catalogue?: string | null };
    current: Partial<Record<Field, FieldValue>>;
    origins?: Record<string, string>;
    applyLabel?: string;
    /** Works a background lookup already found: shown without searching. */
    saved?: CandidateList | null;
    onApply: (fields: Field[], proposal: WorkProposal) => Promise<void> | void;
    onClose: (message?: string) => void;
    /** "None of these" (or n). */
    onNone?: () => Promise<void> | void;
  } = $props();

  type Stage = 'searching' | 'list' | 'loading' | 'chosen' | 'error';
  let stage = $state<Stage>('searching');
  let error = $state('');
  let list = $state<CandidateList>({ candidates: [], best: null });
  let chosen = $state<Candidate | null>(null);
  let proposal = $state<WorkProposal | null>(null);
  let picks = $state<Field[]>([]);
  let applying = $state(false);
  let retry: () => void = search;

  const found = $derived(proposal ? changes(proposal.fields, current, origins) : []);
  const fromBest = $derived(chosen !== null && chosen.id === list.best);

  onMount(search);

  async function search() {
    retry = search;
    stage = 'searching';
    chosen = null;
    proposal = null;
    try {
      list = saved ?? (await api.get<CandidateList>(`/api/v1/lookup/works?${searchParams(query)}`));
      const best = list.candidates.find((c) => c.id === list.best);
      if (best) await choose(best);
      else stage = 'list';
    } catch (e) {
      error = lookupError(e);
      stage = 'error';
    }
  }

  async function choose(candidate: Candidate) {
    retry = () => void choose(candidate);
    chosen = candidate;
    stage = 'loading';
    try {
      proposal = await api.get<WorkProposal>(`/api/v1/lookup/works/${candidate.id}`);
      picks = defaultPicks(changes(proposal.fields, current, origins));
      stage = 'chosen';
    } catch (e) {
      error = lookupError(e);
      stage = 'error';
    }
  }

  async function apply() {
    if (!proposal) return;
    applying = true;
    try {
      await onApply(picks, proposal);
    } catch (e) {
      error = lookupError(e);
      stage = 'error';
    } finally {
      applying = false;
    }
  }

  function toggle(field: Field, on: boolean) {
    picks = on ? [...picks, field] : picks.filter((f) => f !== field);
  }

  function onKeydown(event: KeyboardEvent) {
    if (stage !== 'list' && !(stage === 'chosen' && fromBest)) return;
    const key = pickKey(event);
    if (key === null) return;
    if (key === 'none') {
      event.preventDefault();
      void onNone();
      return;
    }
    const candidate = list.candidates[key];
    if (!candidate) return;
    event.preventDefault();
    void choose(candidate);
  }
</script>

<svelte:window onkeydown={onKeydown} />

<section
  class="space-y-3 rounded border border-clef-graphite-500 bg-clef-graphite-700/40 p-3 text-sm"
  aria-label="Details from MusicBrainz"
  data-testid="work-lookup"
>
  <header class="flex items-center justify-between gap-3">
    <h3 class="font-medium text-clef-ivory">Details from MusicBrainz</h3>
    <button
      type="button"
      onclick={() => onClose()}
      class="text-clef-stone-300 hover:text-clef-ivory"
      aria-label="Close the lookup"
    >
      ✕
    </button>
  </header>

  {#if stage === 'searching'}
    <p class="text-clef-stone-300" role="status">Looking for “{query.title}”…</p>
  {:else if stage === 'loading'}
    <p class="text-clef-stone-300" role="status">Reading {chosen?.title}…</p>
  {:else if stage === 'error'}
    <p class="text-clef-claret" role="alert">{error}</p>
    <button type="button" onclick={() => retry()} class="underline hover:text-clef-ivory">Try again</button>
  {:else if stage === 'chosen' && chosen && proposal}
    <div class="space-y-2" data-testid="lookup-chosen">
      <p>
        {#if fromBest}<span class="text-clef-gold">Found:</span>{/if}
        <span class="text-clef-ivory">{chosen.title}</span>
        <a
          href={proposal.url}
          target="_blank"
          rel="noopener"
          class="ml-1 text-xs text-clef-stone-300/70 underline hover:text-clef-ivory"
        >
          View on MusicBrainz
        </a>
      </p>
      {#if candidateLine(chosen)}<p class="text-xs text-clef-stone-300/70">{candidateLine(chosen)}</p>{/if}

      {#if found.length}
        <ul class="space-y-1" aria-label="Details to fill in">
          {#each found as change (change.field)}
            <li>
              <label class="flex items-start gap-2 {change.fillable ? '' : 'opacity-60'}">
                <input
                  type="checkbox"
                  class="mt-0.5 accent-clef-claret"
                  checked={picks.includes(change.field)}
                  disabled={!change.fillable || applying}
                  onchange={(e) => toggle(change.field, e.currentTarget.checked)}
                />
                <span>
                  <span class="text-clef-stone-300">{change.label}:</span>
                  {change.proposed}
                  {#if change.current}
                    <span class="block text-xs text-clef-stone-300/70">
                      {change.fillable ? 'replaces' : 'kept, you typed'} “{change.current}”
                    </span>
                  {/if}
                </span>
              </label>
            </li>
          {/each}
        </ul>
      {:else}
        <p class="text-clef-stone-300">Nothing to add: the piece already has these details.</p>
      {/if}

      <div class="flex flex-wrap items-center gap-2 pt-1">
        <button
          type="button"
          onclick={apply}
          disabled={applying}
          class="px-3 py-1.5 rounded bg-clef-claret text-clef-ivory font-medium hover:bg-clef-claret/90 disabled:opacity-50"
          data-testid="lookup-apply"
        >
          {applying ? 'Saving…' : found.length && picks.length ? applyLabel : 'Link to this work'}
        </button>
        {#if list.candidates.length > 1 || !fromBest}
          <button
            type="button"
            onclick={() => (stage = 'list')}
            class="px-3 py-1.5 rounded text-clef-stone-300 hover:text-clef-ivory"
          >
            {fromBest ? 'Not this one' : 'Back to the list'}
          </button>
        {/if}
      </div>
    </div>
  {:else if stage === 'list'}
    {#if list.candidates.length}
      <p class="text-clef-stone-300">
        Pick the piece{list.candidates.length > 1 ? ' (or press its number)' : ''}, or choose none of these.
      </p>
      <ol
        class="divide-y divide-clef-graphite-500 rounded border border-clef-graphite-500"
        data-testid="lookup-candidates"
      >
        {#each list.candidates as candidate, index (candidate.id)}
          <li>
            <button
              type="button"
              onclick={() => choose(candidate)}
              class="flex w-full items-start gap-3 px-3 py-2 text-left hover:bg-clef-graphite-700"
            >
              <span class="w-4 shrink-0 text-clef-stone-300/70">{index < 9 ? index + 1 : ''}</span>
              <span class="min-w-0">
                <span class="block text-clef-ivory">{candidate.title}</span>
                {#if candidateLine(candidate)}<span class="block text-xs text-clef-stone-300/70">
                    {candidateLine(candidate)}
                  </span>{/if}
              </span>
            </button>
          </li>
        {/each}
      </ol>
    {:else}
      <p class="text-clef-stone-300">
        MusicBrainz has nothing matching “{query.title}”. Check the spelling, or fill the details in yourself.
      </p>
    {/if}
    <button type="button" onclick={() => onNone()} class="underline text-clef-stone-300 hover:text-clef-ivory">
      None of these
    </button>
  {/if}

  <p class="text-xs text-clef-stone-300/60">
    Data from <a href="https://musicbrainz.org" target="_blank" rel="noopener" class="underline">MusicBrainz</a>. Values
    you typed are never replaced.
  </p>
</section>
