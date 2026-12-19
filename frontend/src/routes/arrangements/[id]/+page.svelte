<script lang="ts">
  import { afterNavigate, goto } from '$app/navigation';
  import { page } from '$app/state';
  import {
    ApiError,
    MAJOR_KEYS,
    MINOR_KEYS,
    OTHER_KEYS,
    PERIODS,
    api,
    formatKey,
    type ArrangementDetail,
    type ArrangementPatch,
    type Part
  } from '$lib/api';
  import AddPartDialog from '$lib/components/library/AddPartDialog.svelte';
  import Difficulty from '$lib/components/library/Difficulty.svelte';
  import { backLabel } from '$lib/navigation/back';
  import TagInput from '$lib/components/library/TagInput.svelte';
  import AddToSetlistDialog from '$lib/components/setlists/AddToSetlistDialog.svelte';
  import WorkLookup from '$lib/components/library/WorkLookup.svelte';
  import {
    savedList,
    stillLooking,
    suggestionLine,
    type CandidateList,
    type Field,
    type WorkProposal
  } from '$lib/lookup/lookup';
  import PdfViewer from '$lib/components/viewer/PdfViewer.svelte';
  import { authState } from '$lib/stores/auth.svelte';
  import { offerUndo } from '$lib/recovery/undo.svelte';
  import Icon from '$lib/components/Icon.svelte';
  import TracksPanel from '$lib/components/tracks/TracksPanel.svelte';
  import { isLoaded, listen, player, stopListening } from '$lib/tracks/player.svelte';
  import { listening, pinnedTo, trackLength } from '$lib/tracks/tracks';

  const LOOKUP_POLL_MS = 15_000;
  const id = $derived(page.params.id as string);

  // Back goes where you came from in the app; opened from a link (nothing
  // to go back to), it's the library.
  let cameFrom = $state<URL | null>(null);
  afterNavigate(({ from, type }) => {
    if (type !== 'enter' && from?.url && from.url.pathname !== page.url.pathname) cameFrom = from.url;
  });
  function back(event: MouseEvent) {
    if (!cameFrom) return;
    event.preventDefault();
    history.back();
  }
  let arrangement = $state<ArrangementDetail | null>(null);
  let error = $state<string | null>(null);
  let activePartId = $state<string | null>(null);
  let addPartOpen = $state(false);
  let tracksOpen = $state(false);
  let addToSetlistOpen = $state(false);
  let notice = $state<string | null>(null);
  let editing = $state(false);
  let saving = $state(false);
  let saveError = $state<string | null>(null);
  let lookupOpen = $state(false);
  // Works a background lookup found (openclef#42), when the panel was
  // opened from its suggestion rather than by Find details.
  let lookupSaved = $state<CandidateList | null>(null);
  let dismissing = $state(false);

  // Edit form fields (strings; lists are joined for editing).
  let form = $state({
    title: '',
    subtitle: '',
    composer: '',
    arranger: '',
    lyricist: '',
    instruments: '',
    key: '',
    catalogue: '',
    year: '',
    period: '',
    difficulty: '',
    notes: ''
  });
  let formTags = $state<string[]>([]);

  const activePart = $derived(arrangement?.parts.find((p) => p.id === activePartId) ?? arrangement?.parts[0] ?? null);
  // The library is shared (openclef#85): any member edits a piece and its
  // parts; deleting a whole piece is for admins (the server enforces both).
  const canDeletePiece = $derived(authState.user?.role === 'admin');
  const credits = $derived(
    arrangement
      ? [
          arrangement.composer.join(' · '),
          arrangement.arranger.length ? `arr. ${arrangement.arranger.join(' · ')}` : ''
        ]
          .filter(Boolean)
          .join(' — ')
      : ''
  );
  // Catalogue number, year and words, under the credits.
  const facts = $derived(
    arrangement
      ? [
          arrangement.opus_catalog_number ?? '',
          arrangement.composition_year ? String(arrangement.composition_year) : '',
          arrangement.lyricist.length ? `words ${arrangement.lyricist.join(' · ')}` : '',
          arrangement.language.join(', ')
        ].filter(Boolean)
      : []
  );
  const LINK_NAMES: Record<string, string> = { musicbrainz: 'MusicBrainz', imslp: 'IMSLP', wikidata: 'Wikidata' };
  const links = $derived((arrangement?.external_links_jsonb ?? []).filter((l) => l.url?.startsWith('https://')));
  const fromMusicBrainz = (field: string) => arrangement?.field_origins[field] === 'musicbrainz';

  async function fillFromMusicBrainz(fields: Field[], proposal: WorkProposal) {
    if (!arrangement) return;
    arrangement = await api.post<ArrangementDetail>(`/api/v1/arrangements/${arrangement.id}/musicbrainz`, {
      work_id: proposal.work_id,
      fields
    });
    lookupOpen = false;
    notice = fields.length
      ? `Filled in ${fields.length} ${fields.length === 1 ? 'detail' : 'details'} from MusicBrainz.`
      : 'Linked to MusicBrainz.';
  }

  function openSuggestion() {
    if (!arrangement?.lookup) return;
    notice = null;
    lookupSaved = savedList(arrangement.lookup);
    lookupOpen = true;
  }

  async function dismissSuggestion() {
    if (!arrangement) return;
    dismissing = true;
    try {
      await api.post(`/api/v1/arrangements/${arrangement.id}/lookup/dismiss`);
      arrangement.lookup = null;
      lookupOpen = false;
      notice = 'Kept your details.';
    } catch {
      notice = 'Could not put the suggestion away. Try again.';
    } finally {
      dismissing = false;
    }
  }

  // While the worker is still looking, check back now and then so the
  // suggestion shows up without a reload.
  $effect(() => {
    if (!arrangement || !stillLooking(arrangement.lookup)) return;
    const pieceId = arrangement.id;
    const timer = setInterval(async () => {
      if (document.hidden) return;
      try {
        const fresh = await api.get<ArrangementDetail>(`/api/v1/arrangements/${pieceId}`);
        if (arrangement?.id === pieceId) arrangement.lookup = fresh.lookup ?? null;
      } catch {
        // Offline or the server restarting: try again next time.
      }
    }, LOOKUP_POLL_MS);
    return () => clearInterval(timer);
  });

  async function load(arrangementId: string) {
    try {
      arrangement = await api.get<ArrangementDetail>(`/api/v1/arrangements/${arrangementId}`);
      error = null;
      if (!arrangement.parts.some((p) => p.id === activePartId)) activePartId = arrangement.parts[0]?.id ?? null;
    } catch (e) {
      error =
        e instanceof ApiError && e.status === 404
          ? "This piece doesn't exist or isn't shared with you."
          : 'Could not load this piece.';
    }
  }

  $effect(() => {
    void load(id);
  });

  function startEditing() {
    if (!arrangement) return;
    form = {
      title: arrangement.title,
      subtitle: arrangement.subtitle ?? '',
      composer: arrangement.composer.join('; '),
      arranger: arrangement.arranger.join('; '),
      lyricist: arrangement.lyricist.join('; '),
      catalogue: arrangement.opus_catalog_number ?? '',
      year: arrangement.composition_year ? String(arrangement.composition_year) : '',
      instruments: arrangement.instrumentation.join(', '),
      key: arrangement.key_signature ?? '',
      period: arrangement.period ?? '',
      difficulty: arrangement.difficulty ? String(arrangement.difficulty) : '',
      notes: arrangement.notes ?? ''
    };
    formTags = [...arrangement.tags];
    saveError = null;
    lookupOpen = false;
    editing = true;
  }

  const split = (value: string, separator: string) =>
    value
      .split(separator)
      .map((s) => s.trim())
      .filter(Boolean);

  async function save(event: SubmitEvent) {
    event.preventDefault();
    if (!arrangement) return;
    saving = true;
    saveError = null;
    const patch: ArrangementPatch = {
      title: form.title.trim(),
      subtitle: form.subtitle.trim() || null,
      // Names are "Last, First": people split on ";", instruments on ",".
      composer: split(form.composer, ';'),
      arranger: split(form.arranger, ';'),
      lyricist: split(form.lyricist, ';'),
      opus_catalog_number: form.catalogue.trim() || null,
      composition_year: /^\d{1,4}$/.test(form.year.trim()) ? Number(form.year.trim()) : null,
      instrumentation: split(form.instruments, ','),
      key_signature: form.key || null,
      period: form.period || null,
      difficulty: form.difficulty ? Number(form.difficulty) : null,
      notes: form.notes.trim() || null,
      tags: formTags
    };
    try {
      arrangement = await api.patch<ArrangementDetail>(`/api/v1/arrangements/${arrangement.id}`, patch);
      editing = false;
    } catch (e) {
      saveError =
        e instanceof ApiError && e.status === 422
          ? 'Check the fields: a title is required.'
          : 'Saving failed. Try again.';
    } finally {
      saving = false;
    }
  }

  async function deleteArrangement() {
    if (!arrangement) return;
    if (!confirm(deleteQuestion())) return;
    try {
      const { id, title } = arrangement;
      await api.delete(`/api/v1/arrangements/${id}`);
      if (player.now?.arrangementId === id) stopListening();
      offerUndo('piece', id, title, () => goto(`/arrangements/${id}`));
      await goto('/');
    } catch {
      saveError = 'Deleting failed.';
    }
  }

  // A piece on setlists can still be deleted: each entry stays, saying it
  // was deleted. Count setlists the viewer can't see too (someone's
  // setlist holding your piece), without naming them.
  function deleteQuestion(): string {
    if (!arrangement) return '';
    const question = `Delete "${arrangement.title}" and all its parts for everyone? Anyone can restore it from Recently deleted.`;
    const count = arrangement.setlists.length + arrangement.hidden_setlist_count;
    if (!count) return question;
    return `${question}\n\nIt's on ${count} ${count === 1 ? 'setlist' : 'setlists'}, which will show it as deleted.`;
  }

  async function removePart(part: Part) {
    if (!arrangement || !confirm(`Remove the "${part.label}" part? Anyone can restore it from Recently deleted.`))
      return;
    try {
      const id = arrangement.id;
      await api.delete(`/api/v1/arrangements/${id}/parts/${part.id}`);
      offerUndo('part', part.id, part.label, async () => {
        // Still on this piece? Show the part again.
        if (arrangement?.id === id) await load(id);
      });
      await load(id);
    } catch {
      saveError = 'Removing the part failed. Try again.';
    }
  }
</script>

<svelte:head><title>{arrangement ? `${arrangement.title} · OpenClef` : 'OpenClef'}</title></svelte:head>

{#if error}
  <div class="max-w-3xl mx-auto px-6 py-16 text-center space-y-4">
    <p class="text-clef-stone-300">{error}</p>
    <a href="/" class="text-clef-claret hover:underline">Back to the library</a>
  </div>
{:else if arrangement}
  <div class="flex flex-col h-[calc(100dvh-3.5rem)]">
    <header class="oc-phone-taps px-4 sm:px-6 pt-4 pb-3 space-y-3 border-b border-clef-graphite-500">
      <a
        href={cameFrom ? `${cameFrom.pathname}${cameFrom.search}` : '/'}
        onclick={back}
        class="inline-flex items-center max-md:min-h-11 max-md:-my-2 text-sm text-clef-stone-300/70 hover:text-clef-ivory"
        data-testid="back"
      >
        ← {backLabel(cameFrom)}
      </a>

      {#if editing}
        <form onsubmit={save} class="grid grid-cols-1 sm:grid-cols-6 gap-3 text-sm max-w-5xl">
          <label class="sm:col-span-3">
            <span class="text-clef-stone-300">Title</span>{#if fromMusicBrainz('title')}<span class="mb-tag">
                MusicBrainz
              </span>{/if}
            <input bind:value={form.title} required class="oc-field" />
          </label>
          <label class="sm:col-span-3">
            <span class="text-clef-stone-300">Subtitle</span>
            <input bind:value={form.subtitle} class="oc-field" />
          </label>
          <label class="sm:col-span-2">
            <span class="text-clef-stone-300">Composer</span>{#if fromMusicBrainz('composer')}<span class="mb-tag">
                MusicBrainz
              </span>{/if}
            <input bind:value={form.composer} placeholder="Last, First; separate several with ;" class="oc-field" />
          </label>
          <label class="sm:col-span-2">
            <span class="text-clef-stone-300">Arranger</span>
            <input bind:value={form.arranger} placeholder="Last, First; separate several with ;" class="oc-field" />
          </label>
          <label class="sm:col-span-2">
            <span class="text-clef-stone-300">Lyricist</span>{#if fromMusicBrainz('lyricist')}<span class="mb-tag">
                MusicBrainz
              </span>{/if}
            <input bind:value={form.lyricist} placeholder="Last, First; separate several with ;" class="oc-field" />
          </label>
          <label class="sm:col-span-2">
            <span class="text-clef-stone-300">Catalogue</span>{#if fromMusicBrainz('opus_catalog_number')}<span
                class="mb-tag"
              >
                MusicBrainz
              </span>{/if}
            <input bind:value={form.catalogue} placeholder="e.g. op. 27 no. 2, BWV 1068" class="oc-field" />
          </label>
          <label class="sm:col-span-2">
            <span class="text-clef-stone-300">Year composed</span>{#if fromMusicBrainz('composition_year')}<span
                class="mb-tag"
              >
                MusicBrainz
              </span>{/if}
            <input
              bind:value={form.year}
              inputmode="numeric"
              pattern="\d{'{'}1,4{'}'}"
              placeholder="e.g. 1801"
              class="oc-field"
            />
          </label>
          <label class="sm:col-span-2">
            <span class="text-clef-stone-300">Instruments</span>
            <input bind:value={form.instruments} placeholder="e.g. Piano, Cello" class="oc-field" />
          </label>
          <label class="sm:col-span-2">
            <span class="text-clef-stone-300">Key</span>{#if fromMusicBrainz('key_signature')}<span class="mb-tag">
                MusicBrainz
              </span>{/if}
            <select bind:value={form.key} class="oc-field">
              <option value="">—</option>
              <optgroup label="Major">
                {#each MAJOR_KEYS as key (key)}<option value={key}>{formatKey(key)}</option>{/each}
              </optgroup>
              <optgroup label="Minor">
                {#each MINOR_KEYS as key (key)}<option value={key}>{formatKey(key)}</option>{/each}
              </optgroup>
              <optgroup label="Other">
                {#each OTHER_KEYS as key (key)}<option value={key}>{key}</option>{/each}
              </optgroup>
            </select>
          </label>
          <label class="sm:col-span-2">
            <span class="text-clef-stone-300">Period</span>
            <select bind:value={form.period} class="oc-field">
              <option value="">—</option>
              {#each PERIODS as period (period)}<option value={period}>{period}</option>{/each}
            </select>
          </label>
          <label class="sm:col-span-2">
            <span class="text-clef-stone-300">Difficulty</span>
            <select bind:value={form.difficulty} class="oc-field">
              <option value="">—</option>
              {#each [1, 2, 3, 4, 5] as level (level)}<option value={String(level)}>{'★'.repeat(level)}</option>{/each}
            </select>
          </label>
          <div class="sm:col-span-6">
            <label for="edit-tags" class="text-clef-stone-300">Tags</label>
            <TagInput id="edit-tags" bind:tags={formTags} placeholder="e.g. Hymns, Choral, Movie Soundtrack" />
          </div>
          <label class="sm:col-span-6">
            <span class="text-clef-stone-300">Notes</span>
            <textarea bind:value={form.notes} rows="2" class="oc-field"></textarea>
          </label>

          {#if arrangement.parts.length}
            <div class="sm:col-span-6 space-y-1">
              <span class="text-clef-stone-300">Parts</span>
              <ul class="flex flex-wrap gap-2">
                {#each arrangement.parts as part (part.id)}
                  <li class="flex items-center gap-2 rounded border border-clef-graphite-500 px-2 py-1">
                    {part.label}
                    <button
                      type="button"
                      onclick={() => removePart(part)}
                      class="text-clef-stone-300/70 hover:text-clef-claret"
                      aria-label="Remove part {part.label}"
                    >
                      ✕
                    </button>
                  </li>
                {/each}
              </ul>
            </div>
          {/if}

          <div class="sm:col-span-6 flex flex-wrap items-center gap-2">
            <button
              type="submit"
              disabled={saving}
              class="px-4 py-2 rounded bg-clef-claret text-clef-ivory font-medium hover:bg-clef-claret/90 disabled:opacity-50"
            >
              {saving ? 'Saving…' : 'Save'}
            </button>
            <button
              type="button"
              onclick={() => (editing = false)}
              class="px-4 py-2 rounded text-clef-stone-300 hover:text-clef-ivory"
            >
              Cancel
            </button>
            {#if canDeletePiece}
              <button
                type="button"
                onclick={deleteArrangement}
                class="ml-auto px-3 py-2 rounded text-clef-claret hover:bg-clef-claret/10"
              >
                Delete piece
              </button>
            {/if}
          </div>
        </form>
      {:else}
        <div class="flex flex-wrap items-start justify-between gap-3">
          <div class="min-w-0 space-y-1">
            <h1 class="font-serif text-2xl sm:text-3xl leading-tight">{arrangement.title}</h1>
            {#if arrangement.subtitle}<p class="text-clef-stone-300">{arrangement.subtitle}</p>{/if}
            {#if credits}<p class="text-sm text-clef-stone-300/80">{credits}</p>{/if}
            {#if facts.length}<p class="text-sm text-clef-stone-300/80" data-testid="piece-facts">
                {facts.join(' · ')}
              </p>{/if}
            {#if arrangement.added_by_username || links.length}
              <p class="text-xs text-clef-stone-300/70">
                {#if arrangement.added_by_username}Added by {arrangement.added_by_username}{/if}
                {#each links as link, i (link.url)}{#if i || arrangement.added_by_username}<span aria-hidden="true">
                      {' · '}
                    </span>{/if}<a
                    href={link.url}
                    target="_blank"
                    rel="noopener"
                    class="underline hover:text-clef-ivory"
                  >
                    {LINK_NAMES[link.type] ?? link.type}
                  </a>{/each}
              </p>
            {/if}
            <div class="flex flex-wrap items-center gap-2 pt-1 text-xs">
              {#if arrangement.key_signature}<span class="px-2 py-0.5 rounded-full bg-clef-graphite-700">
                  {formatKey(arrangement.key_signature)}
                </span>{/if}
              {#if arrangement.period}<span class="px-2 py-0.5 rounded-full bg-clef-graphite-700">
                  {arrangement.period}
                </span>{/if}
              {#each arrangement.instrumentation as instrument (instrument)}
                <span class="px-2 py-0.5 rounded-full bg-clef-midnight text-clef-stone-100">{instrument}</span>
              {/each}
              <Difficulty value={arrangement.difficulty} />
            </div>
            {#if arrangement.tags.length}
              <ul class="flex flex-wrap items-center gap-1.5 pt-1 text-xs" aria-label="Tags">
                {#each arrangement.tags as tag (tag)}
                  <li>
                    <a
                      href="/?{new URLSearchParams({ tag })}"
                      class="block px-2 py-0.5 rounded-full border border-clef-graphite-500 text-clef-stone-300 hover:border-clef-claret hover:text-clef-ivory"
                      title="Show pieces tagged {tag}"
                      data-testid="piece-tag"
                    >
                      #{tag}
                    </a>
                  </li>
                {/each}
              </ul>
            {/if}
          </div>
          <div class="flex flex-wrap gap-2 text-sm">
            {#if arrangement.parts.length}
              <button
                type="button"
                onclick={() => (addToSetlistOpen = true)}
                class="px-3 py-1.5 rounded border border-clef-graphite-500 hover:border-clef-claret"
              >
                Add to setlist
              </button>
            {/if}
            <button
              type="button"
              onclick={() => (addPartOpen = true)}
              class="px-3 py-1.5 rounded border border-clef-graphite-500 hover:border-clef-claret"
            >
              Add part
            </button>
            <button
              type="button"
              onclick={() => (tracksOpen = !tracksOpen)}
              aria-expanded={tracksOpen}
              class="px-3 py-1.5 rounded border border-clef-graphite-500 hover:border-clef-claret"
              data-testid="tracks-button"
            >
              Tracks{#if arrangement.tracks?.length}{` (${arrangement.tracks.length})`}{/if}
            </button>
            <button
              type="button"
              onclick={() => {
                notice = null;
                lookupSaved = null;
                lookupOpen = !lookupOpen;
              }}
              aria-expanded={lookupOpen}
              class="px-3 py-1.5 rounded border border-clef-graphite-500 hover:border-clef-claret"
              data-testid="find-details"
            >
              Find details
            </button>
            <button
              type="button"
              onclick={startEditing}
              class="px-3 py-1.5 rounded border border-clef-graphite-500 hover:border-clef-claret"
            >
              Edit
            </button>
          </div>
        </div>
      {/if}

      {#if !editing && !lookupOpen && suggestionLine(arrangement.lookup)}
        <div
          class="max-w-3xl flex flex-wrap items-center gap-x-3 gap-y-2 rounded border border-clef-gold/40 bg-clef-graphite-700/40 px-3 py-2 text-sm"
          role="status"
          data-testid="lookup-suggestion"
        >
          <span>{suggestionLine(arrangement.lookup)}</span>
          {#if arrangement.lookup && !stillLooking(arrangement.lookup)}
            <span class="flex flex-wrap gap-2">
              <button
                type="button"
                onclick={openSuggestion}
                class="px-3 py-1 rounded bg-clef-claret text-clef-ivory font-medium hover:bg-clef-claret/90"
                data-testid="suggestion-open"
              >
                {arrangement.lookup.best ? 'Review' : 'Choose'}
              </button>
              <button
                type="button"
                onclick={dismissSuggestion}
                disabled={dismissing}
                class="px-3 py-1 rounded text-clef-stone-300 hover:text-clef-ivory disabled:opacity-50"
                data-testid="suggestion-dismiss"
              >
                Keep my details
              </button>
            </span>
          {/if}
        </div>
      {/if}

      {#if lookupOpen && !editing}
        <div class="max-w-3xl">
          <WorkLookup
            query={{
              title: arrangement.title,
              composer: arrangement.composer,
              arranger: arrangement.arranger,
              catalogue: arrangement.opus_catalog_number
            }}
            current={arrangement}
            origins={arrangement.field_origins}
            saved={lookupSaved}
            onApply={fillFromMusicBrainz}
            onClose={(message) => {
              lookupOpen = false;
              notice = message ?? null;
            }}
            onNone={lookupSaved
              ? dismissSuggestion
              : () => {
                  lookupOpen = false;
                  notice = 'Nothing filled in.';
                }}
          />
        </div>
      {/if}

      {#if tracksOpen && !editing}
        <TracksPanel {arrangement} onChanged={() => load(id)} onClose={() => (tracksOpen = false)} />
      {:else if arrangement.tracks?.length && !editing}
        <!-- Practice tracks at a glance (openclef#95); the panel manages them. -->
        <ul class="flex flex-wrap items-center gap-2 text-xs" aria-label="Practice tracks" data-testid="track-chips">
          {#each arrangement.tracks as track (track.id)}
            {const sounding = $derived(isLoaded(track.id) && player.playing)}
            {const part = $derived(pinnedTo(track, arrangement.parts))}
            <li>
              <button
                type="button"
                onclick={() => listen(listening(track, arrangement!))}
                aria-label={sounding ? `Pause ${track.label}` : `Play ${track.label}`}
                class="flex min-h-9 items-center gap-1.5 rounded-full border border-clef-graphite-500 px-3 hover:border-clef-claret"
              >
                <Icon name={sounding ? 'pause' : 'play'} class="h-3.5 w-3.5" />
                {track.label}{#if part}<span class="text-clef-stone-300/70">{` · ${part}`}</span>{/if}
                {#if track.format === 'midi'}<span class="text-clef-stone-300/70">
                    MIDI
                  </span>{:else if trackLength(track)}<span class="text-clef-stone-300/70">
                    {trackLength(track)}
                  </span>{/if}
              </button>
            </li>
          {/each}
        </ul>
      {/if}

      {#if arrangement.setlists.length && !editing}
        <p class="text-xs text-clef-stone-300/70">
          On {arrangement.setlists.length === 1 ? 'setlist' : 'setlists'}
          {#each arrangement.setlists as setlist, i (setlist.id)}{i ? ', ' : ' '}<a
              href="/setlists/{setlist.id}"
              class="text-clef-stone-100 hover:text-clef-claret"
            >
              {setlist.name}
            </a>{/each}
        </p>
      {/if}
      {#if notice}<p class="text-sm text-clef-stone-100">{notice}</p>{/if}
      {#if saveError}<p class="text-sm text-clef-claret">{saveError}</p>{/if}

      {#if arrangement.parts.length > 1}
        <div role="tablist" aria-label="Parts" class="flex gap-1 overflow-x-auto text-sm">
          {#each arrangement.parts as part (part.id)}
            <button
              type="button"
              role="tab"
              aria-selected={part.id === activePart?.id}
              onclick={() => (activePartId = part.id)}
              class="shrink-0 px-3 py-1.5 rounded-t border-b-2 {part.id === activePart?.id
                ? 'border-clef-claret text-clef-ivory'
                : 'border-transparent text-clef-stone-300 hover:text-clef-ivory'}"
            >
              {part.label}
            </button>
          {/each}
        </div>
      {/if}
    </header>

    <section class="flex-1 min-h-[60vh]">
      {#if activePart}
        {#key activePart.id}
          <PdfViewer
            url={`/api/v1/parts/${activePart.id}/file`}
            downloadUrl={`/api/v1/parts/${activePart.id}/file?download=1`}
            partId={activePart.id}
            title={`${arrangement.title} · ${activePart.label}`}
            piece={{ id: arrangement.id, title: arrangement.title }}
          />
        {/key}
      {:else}
        <div class="h-full flex flex-col items-center justify-center gap-3 text-clef-stone-300">
          <p>This piece has no parts yet.</p>
          <button type="button" onclick={() => (addPartOpen = true)} class="text-clef-claret hover:underline">
            Add one
          </button>
        </div>
      {/if}
    </section>
  </div>

  <AddToSetlistDialog
    bind:open={addToSetlistOpen}
    arrangementId={arrangement.id}
    partId={activePart && activePart.id !== arrangement.parts[0]?.id ? activePart.id : null}
    onAdded={async (setlist) => {
      notice = `Added to "${setlist.name}" (${setlist.item_count} ${setlist.item_count === 1 ? 'piece' : 'pieces'}).`;
      await load(id);
    }}
  />

  <AddPartDialog
    bind:open={addPartOpen}
    arrangementId={arrangement.id}
    onAdded={async (part) => {
      await load(id);
      activePartId = part.id;
    }}
  />
{:else}
  <p class="px-6 py-10 text-sm text-clef-stone-300/70">Loading…</p>
{/if}

<style>
  .mb-tag {
    margin-left: 0.5rem;
    padding: 0 0.375rem;
    border-radius: 9999px;
    font-size: 0.65rem;
    background: color-mix(in srgb, var(--color-clef-gold) 20%, transparent);
    color: var(--color-clef-gold);
  }
</style>
