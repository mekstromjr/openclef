<script lang="ts">
  import {
    MAJOR_KEYS,
    MINOR_KEYS,
    OTHER_KEYS,
    PART_TYPES,
    formatKey,
    uploadArrangement,
    uploadErrorMessage,
    type PartType,
    type UploadMetadata
  } from '$lib/api';
  import type { Suggestions } from '$lib/pdf/inspect';
  import type { PDFDocumentProxy } from 'pdfjs-dist';
  import { tick } from 'svelte';
  import TagInput from './TagInput.svelte';
  import WorkLookup from './WorkLookup.svelte';
  import {
    FIELD_LABELS,
    lookupHints,
    sameValue,
    showValue,
    type Field,
    type FieldValue,
    type WorkProposal
  } from '$lib/lookup/lookup';
  import Modal from '$lib/components/Modal.svelte';

  let {
    open = $bindable(false),
    knownInstruments = [],
    onUploaded
  }: {
    open?: boolean;
    knownInstruments?: string[];
    onUploaded: () => void;
  } = $props();

  type Status = 'queued' | 'uploading' | 'done' | 'failed';
  type QueuedFile = { file: File; status: Status; progress: number; error?: string };

  let dialog = $state<HTMLDialogElement>();
  let fileInput: HTMLInputElement;
  let queue = $state<QueuedFile[]>([]);
  let dragging = $state(false);
  let busy = $state(false);

  // Optional details, only offered for a single file.
  let title = $state('');
  let composer = $state('');
  let arranger = $state('');
  let instruments = $state('');
  let keySignature = $state('');
  let difficulty = $state('');
  let partType = $state<PartType>('Full Score');
  // Tags go on every file in the batch (openclef#77).
  let tags = $state<string[]>([]);

  // First-page preview + suggestions, for a single queued file.
  let previewCanvas = $state<HTMLCanvasElement>();
  let previewState = $state<'idle' | 'loading' | 'ready' | 'failed'>('idle');
  let previewUrl = $state<string | null>(null);
  let suggestions = $state<Suggestions>({});
  let previewedFile: File | null = null;
  // pdf.js keeps a whole copy of the file in its worker until destroyed.
  let previewDoc: PDFDocumentProxy | null = null;

  // MusicBrainz lookup (openclef#42): what it put in the form, and the
  // details the form has no field for, sent with the upload.
  let lookupOpen = $state(false);
  let lookupNotice = $state<string | null>(null);
  let lookedUp = $state<{
    proposal: WorkProposal;
    filled: Partial<Record<Field, FieldValue>>;
    extra: Partial<Record<Field, FieldValue>>;
  } | null>(null);

  const single = $derived(queue.length === 1);
  // Several files: look each up on MusicBrainz in the background (openclef#42).
  let lookUpAll = $state(false);
  let lookedUpBatch = $state(false);
  const finished = $derived(queue.length > 0 && queue.every((q) => q.status === 'done' || q.status === 'failed'));

  $effect(() => {
    const file = single ? queue[0].file : null;
    if (file && file !== previewedFile) void preview(file);
    if (!file) clearPreview();
  });

  // Leaving the page with a preview open still releases it.
  $effect(() => clearPreview);

  function clearPreview() {
    previewedFile = null;
    void previewDoc?.loadingTask.destroy();
    previewDoc = null;
    previewState = 'idle';
    suggestions = {};
    if (previewUrl) URL.revokeObjectURL(previewUrl);
    previewUrl = null;
  }

  async function preview(file: File) {
    clearPreview();
    previewedFile = file;
    previewState = 'loading';
    previewUrl = URL.createObjectURL(file);
    try {
      const { openPdf, renderFirstPage, suggestMetadata } = await import('$lib/pdf/inspect');
      const doc = await openPdf(file);
      if (previewedFile !== file) {
        // Another file (or none) replaced this one while it opened.
        void doc.loadingTask.destroy();
        return;
      }
      previewDoc = doc;
      await tick();
      if (previewedFile !== file || !previewCanvas) return;
      await renderFirstPage(doc, previewCanvas, 224);
      previewState = 'ready';
      const found = await suggestMetadata(doc);
      if (previewedFile !== file) return;
      suggestions = found;
      // Fill only what the user hasn't typed yet.
      if (!title && found.title) title = found.title.value;
      if (!composer && found.composer) composer = found.composer.value;
      if (!arranger && found.arranger) arranger = found.arranger.value;
      if (!keySignature && found.key) keySignature = found.key.value;
    } catch {
      if (previewedFile === file) previewState = 'failed';
    }
  }

  // The form's values as lookup fields, with the details it has no field for.
  function formFields(): Partial<Record<Field, FieldValue>> {
    return {
      ...(lookedUp?.extra ?? {}),
      title: title.trim(),
      composer: list(composer, ';') ?? [],
      arranger: list(arranger, ';') ?? [],
      key_signature: keySignature
    };
  }

  // Where each form value came from, so a lookup leaves typed ones alone.
  function formOrigins(): Record<string, string> {
    const now = formFields();
    const pdf: Partial<Record<Field, string | undefined>> = {
      title: suggestions.title?.value,
      composer: suggestions.composer?.value,
      arranger: suggestions.arranger?.value,
      key_signature: suggestions.key?.value
    };
    const raw: Partial<Record<Field, string>> = { title, composer, arranger, key_signature: keySignature };
    const origins: Record<string, string> = {};
    for (const field of ['title', 'composer', 'arranger', 'key_signature'] as Field[]) {
      if (!raw[field]?.trim()) continue;
      if (lookedUp && field in lookedUp.filled && sameValue(lookedUp.filled[field], now[field]))
        origins[field] = 'musicbrainz';
      else origins[field] = raw[field] === pdf[field] ? 'pdf' : 'user';
    }
    return origins;
  }

  function useLookup(fields: Field[], proposal: WorkProposal) {
    const filled: Partial<Record<Field, FieldValue>> = {};
    const extra: Partial<Record<Field, FieldValue>> = {};
    for (const field of fields) {
      const value = proposal.fields[field];
      filled[field] = value;
      if (field === 'title') title = String(value ?? '');
      else if (field === 'composer') composer = (value as string[]).join('; ');
      else if (field === 'arranger') arranger = (value as string[]).join('; ');
      else if (field === 'key_signature') keySignature = String(value ?? '');
      else extra[field] = value;
    }
    lookedUp = { proposal, filled, extra };
    lookupOpen = false;
    const shown = Object.entries(extra).map(
      ([field, value]) => `${FIELD_LABELS[field as Field]} ${showValue(field as Field, value)}`
    );
    lookupNotice = shown.length ? `Also added from MusicBrainz: ${shown.join(' · ')}.` : 'Linked to MusicBrainz.';
  }

  function forgetLookup() {
    lookedUp = null;
    lookupNotice = null;
  }

  function reset() {
    clearPreview();
    lookupOpen = false;
    forgetLookup();
    queue = [];
    title = composer = arranger = instruments = keySignature = difficulty = '';
    tags = [];
    partType = 'Full Score';
    lookUpAll = false;
    lookedUpBatch = false;
  }

  /** Every way out (the buttons, Escape, the page closing it) ends in
   * the dialog's own close event, and so here: the library refreshes and
   * the next opening starts empty (openclef#101). */
  function closed() {
    const uploadedAny = queue.some((q) => q.status === 'done');
    open = false;
    reset();
    if (uploadedAny) onUploaded();
  }

  function close() {
    if (!busy) dialog?.close();
  }

  function addFiles(files: FileList | File[]) {
    const pdfs = Array.from(files).filter((f) => f.type === 'application/pdf' || f.name.toLowerCase().endsWith('.pdf'));
    queue = [...queue, ...pdfs.map((file) => ({ file, status: 'queued' as Status, progress: 0 }))];
  }

  // Names are "Last, First", so people lists split on semicolons;
  // instrument names never contain commas, so those split on commas.
  function list(value: string, separator: ',' | ';'): string[] | undefined {
    const items = value
      .split(separator)
      .map((s) => s.trim())
      .filter(Boolean);
    return items.length ? items : undefined;
  }

  function metadataForSingle(): UploadMetadata {
    const metadata: UploadMetadata = {};
    if (title.trim()) metadata.title = title.trim();
    const composers = list(composer, ';');
    const arrangers = list(arranger, ';');
    const instrumentList = list(instruments, ',');
    if (composers) metadata.composer = composers;
    if (arrangers) metadata.arranger = arrangers;
    if (instrumentList) metadata.instrumentation = instrumentList;
    if (keySignature) metadata.key_signature = keySignature;
    if (difficulty) metadata.difficulty = Number(difficulty);
    if (lookedUp) {
      const extra = lookedUp.extra;
      if (extra.lyricist) metadata.lyricist = extra.lyricist as string[];
      if (extra.opus_catalog_number) metadata.opus_catalog_number = String(extra.opus_catalog_number);
      if (extra.composition_year) metadata.composition_year = Number(extra.composition_year);
      if (extra.language) metadata.language = extra.language as string[];
      metadata.musicbrainz_work_id = lookedUp.proposal.work_id;
      metadata.external_links_jsonb = lookedUp.proposal.links;
    }
    return metadata;
  }

  async function uploadAll(event: SubmitEvent) {
    event.preventDefault();
    busy = true;
    // One batch per press of Upload, so the notification counts these files.
    const lookUp = !single && lookUpAll ? { batch: crypto.randomUUID() } : undefined;
    lookedUpBatch = Boolean(lookUp);
    const metadata: UploadMetadata = single ? metadataForSingle() : {};
    const origins = single && lookedUp ? lookupHints(lookedUp.filled, formFields()) : [];
    if (tags.length) metadata.tags = tags;
    for (const item of queue) {
      if (item.status === 'done') continue;
      item.status = 'uploading';
      item.error = undefined;
      try {
        await uploadArrangement(item.file, {
          metadata,
          partType,
          origins,
          lookUp,
          onProgress: (fraction) => (item.progress = fraction)
        });
        item.status = 'done';
        item.progress = 1;
      } catch (error) {
        item.status = 'failed';
        item.error = uploadErrorMessage(error);
      }
    }
    busy = false;
  }

  function formatSize(bytes: number): string {
    return bytes > 1024 * 1024 ? `${(bytes / 1024 / 1024).toFixed(1)} MB` : `${Math.ceil(bytes / 1024)} KB`;
  }
</script>

<Modal
  bind:dialog
  {open}
  {busy}
  width={single && !finished ? 'w-[min(52rem,calc(100vw-2rem))]' : 'w-[min(36rem,calc(100vw-2rem))]'}
  onclose={closed}
>
  <form onsubmit={uploadAll} class="p-6 space-y-5">
    <header class="flex items-start justify-between gap-4">
      <div>
        <h2 class="text-xl font-serif font-semibold">Add music</h2>
        <p class="text-sm text-clef-stone-300/70">
          One PDF per piece. Titles and composers are read from the PDF when it has them.
        </p>
      </div>
      <button
        type="button"
        onclick={close}
        disabled={busy}
        class="text-clef-stone-300 hover:text-clef-ivory disabled:opacity-40"
        aria-label="Close"
      >
        ✕
      </button>
    </header>

    <!-- svelte-ignore a11y_no_static_element_interactions -->
    <div
      ondragover={(e) => {
        e.preventDefault();
        dragging = true;
      }}
      ondragleave={() => (dragging = false)}
      ondrop={(e) => {
        e.preventDefault();
        dragging = false;
        if (e.dataTransfer?.files) addFiles(e.dataTransfer.files);
      }}
      class="rounded-lg border-2 border-dashed p-6 text-center transition-colors {dragging
        ? 'border-clef-claret bg-clef-claret/10'
        : 'border-clef-graphite-500'}"
    >
      <p class="text-sm text-clef-stone-300">Drop PDFs here, or</p>
      <button
        type="button"
        onclick={() => fileInput.click()}
        disabled={busy}
        class="mt-2 px-3 py-1.5 rounded border border-clef-graphite-500 hover:border-clef-claret text-sm"
      >
        Choose files
      </button>
      <input
        bind:this={fileInput}
        type="file"
        accept="application/pdf,.pdf"
        multiple
        class="hidden"
        onchange={(e) => {
          const input = e.currentTarget as HTMLInputElement;
          if (input.files) addFiles(input.files);
          input.value = '';
        }}
      />
    </div>

    {#if queue.length}
      <ul class="space-y-2 max-h-48 overflow-y-auto">
        {#each queue as item, index (index)}
          <li class="text-sm">
            <div class="flex items-center justify-between gap-3">
              <span class="truncate">{item.file.name}</span>
              <span class="shrink-0 text-xs {item.status === 'failed' ? 'text-clef-claret' : 'text-clef-stone-300/70'}">
                {#if item.status === 'done'}Added{:else if item.status === 'failed'}Failed{:else if item.status === 'uploading'}{Math.round(
                    item.progress * 100
                  )}%{:else}{formatSize(item.file.size)}{/if}
              </span>
            </div>
            {#if item.status === 'uploading' || item.status === 'done'}
              <div class="mt-1 h-1 rounded bg-clef-graphite-700 overflow-hidden">
                <div class="h-full bg-clef-claret transition-[width]" style="width: {item.progress * 100}%"></div>
              </div>
            {/if}
            {#if item.error}
              <p class="text-xs text-clef-claret mt-0.5">{item.error}</p>
            {/if}
          </li>
        {/each}
      </ul>
    {/if}

    {#if single && !finished}
      <div class="grid grid-cols-1 sm:grid-cols-[14rem_1fr] gap-5 items-start">
        <figure class="space-y-1">
          <div
            class="relative w-56 max-w-full min-h-72 rounded bg-clef-ivory/95 overflow-hidden flex items-center justify-center"
          >
            <canvas bind:this={previewCanvas} class="block {previewState === 'ready' ? '' : 'hidden'}"></canvas>
            {#if previewState === 'loading'}
              <span class="text-clef-stone-600 text-sm">Rendering…</span>
            {:else if previewState === 'failed'}
              <span class="text-clef-stone-600 text-sm px-3 text-center">No preview for this file.</span>
            {/if}
          </div>
          {#if previewUrl}
            <figcaption class="text-xs">
              <a href={previewUrl} target="_blank" rel="noopener" class="text-clef-stone-300/70 hover:text-clef-ivory">
                Open full size
              </a>
            </figcaption>
          {/if}
        </figure>
        <fieldset class="grid grid-cols-1 sm:grid-cols-2 gap-3 text-sm" disabled={busy}>
          <legend class="sr-only">Details (optional)</legend>
          <label class="sm:col-span-2">
            <span class="text-clef-stone-300">
              Title
            </span>{#if suggestions.title && title === suggestions.title.value}<span class="tag">from PDF</span>{/if}
            <input bind:value={title} placeholder="From the PDF or file name" class="field" />
          </label>
          <label>
            <span class="text-clef-stone-300">
              Composer
            </span>{#if suggestions.composer && composer === suggestions.composer.value}<span class="tag">
                from PDF
              </span>{/if}
            <input bind:value={composer} placeholder="Last, First; separate several with ;" class="field" />
          </label>
          <label>
            <span class="text-clef-stone-300">
              Arranger
            </span>{#if suggestions.arranger && arranger === suggestions.arranger.value}<span class="tag">
                from PDF
              </span>{/if}
            <input bind:value={arranger} placeholder="Last, First; separate several with ;" class="field" />
          </label>
          <label class="sm:col-span-2">
            <span class="text-clef-stone-300">Instruments</span>
            <input bind:value={instruments} list="known-instruments" placeholder="e.g. Piano, Cello" class="field" />
            <datalist id="known-instruments">
              {#each knownInstruments as name (name)}<option value={name}></option>{/each}
            </datalist>
          </label>
          <label>
            <span class="text-clef-stone-300">
              Key
            </span>{#if suggestions.key && keySignature === suggestions.key.value}<span class="tag">from PDF</span>{/if}
            <select bind:value={keySignature} class="field">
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
          <label>
            <span class="text-clef-stone-300">Difficulty</span>
            <select bind:value={difficulty} class="field">
              <option value="">—</option>
              {#each [1, 2, 3, 4, 5] as level (level)}<option value={String(level)}>{'★'.repeat(level)}</option>{/each}
            </select>
          </label>
          {#if previewState === 'ready' && !suggestions.title && !suggestions.composer}
            <p class="sm:col-span-2 text-xs text-clef-stone-300/60">
              Nothing to read automatically (likely a scan). Use the preview to fill in the details.
            </p>
          {/if}
          <div class="sm:col-span-2 space-y-2">
            {#if lookupOpen}
              <WorkLookup
                query={{ title, composer: list(composer, ';') ?? [], arranger: list(arranger, ';') ?? [] }}
                current={formFields()}
                origins={formOrigins()}
                applyLabel="Fill in these details"
                onApply={useLookup}
                onClose={(message) => {
                  lookupOpen = false;
                  lookupNotice = message ?? lookupNotice;
                }}
              />
            {:else}
              <button
                type="button"
                onclick={() => (lookupOpen = true)}
                disabled={!title.trim()}
                class="text-sm underline text-clef-stone-300 hover:text-clef-ivory disabled:no-underline disabled:opacity-50"
                data-testid="upload-find-details"
              >
                Find details on MusicBrainz
              </button>
            {/if}
            {#if lookupNotice}
              <p class="text-xs text-clef-gold" role="status">
                {lookupNotice}
                {#if lookedUp}<button
                    type="button"
                    onclick={forgetLookup}
                    class="ml-1 underline text-clef-stone-300 hover:text-clef-ivory"
                  >
                    Remove
                  </button>{/if}
              </p>
            {/if}
          </div>
        </fieldset>
      </div>
    {/if}

    {#if queue.length && !finished}
      <label class="block text-sm">
        <span class="text-clef-stone-300">Each file is a</span>
        <select bind:value={partType} disabled={busy} class="field">
          {#each PART_TYPES as type (type)}<option value={type}>{type}</option>{/each}
        </select>
      </label>
      <div class="text-sm">
        <label for="upload-tags" class="text-clef-stone-300">Tags</label>
        {#if queue.length > 1}<span class="text-xs text-clef-stone-300/60"> (added to every file)</span>{/if}
        <TagInput id="upload-tags" bind:tags placeholder="e.g. Hymns, Choral" />
      </div>
      {#if queue.length > 1}
        <label class="flex items-start gap-2 text-sm">
          <input
            type="checkbox"
            bind:checked={lookUpAll}
            class="mt-0.5 accent-clef-claret"
            data-testid="upload-look-up"
          />
          <span>
            Look up details on MusicBrainz after uploading
            <span class="block text-xs text-clef-stone-300/60">
              Each piece is searched by its title and composer. Likely matches wait on the piece's page for you to
              accept; nothing changes by itself.
            </span>
          </span>
        </label>
      {/if}
    {/if}

    {#if finished && lookedUpBatch}
      <p class="text-sm text-clef-stone-300" role="status" data-testid="upload-look-up-notice">
        MusicBrainz is looking the pieces up. You'll get a notification when the suggestions are ready.
      </p>
    {/if}

    <footer class="flex justify-end gap-2 pt-1">
      {#if finished}
        <button
          type="button"
          onclick={close}
          class="px-4 py-2 rounded bg-clef-claret text-clef-ivory font-medium hover:bg-clef-claret/90"
        >
          Done
        </button>
      {:else}
        <button
          type="button"
          onclick={close}
          disabled={busy}
          class="px-4 py-2 rounded text-clef-stone-300 hover:text-clef-ivory disabled:opacity-40"
        >
          Cancel
        </button>
        <button
          type="submit"
          disabled={busy || queue.length === 0}
          class="px-4 py-2 rounded bg-clef-claret text-clef-ivory font-medium hover:bg-clef-claret/90 disabled:opacity-50"
        >
          {busy ? 'Uploading…' : queue.length > 1 ? `Upload ${queue.length} files` : 'Upload'}
        </button>
      {/if}
    </footer>
  </form>
</Modal>

<style>
  .field {
    margin-top: 0.25rem;
    width: 100%;
    padding: 0.5rem 0.75rem;
    border-radius: 0.25rem;
    background: var(--color-clef-graphite-700);
    border: 1px solid var(--color-clef-graphite-500);
    color: var(--color-clef-stone-100);
  }
  .tag {
    margin-left: 0.5rem;
    padding: 0 0.375rem;
    border-radius: 9999px;
    font-size: 0.65rem;
    background: color-mix(in srgb, var(--color-clef-gold) 20%, transparent);
    color: var(--color-clef-gold);
  }
  .field:focus {
    outline: none;
    border-color: var(--color-clef-claret);
  }
</style>
