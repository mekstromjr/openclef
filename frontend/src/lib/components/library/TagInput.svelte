<script lang="ts">
  /**
   * Tags as removable chips plus a box to type more (openclef#77). Typing
   * suggests tags already used on pieces you can open; Enter or a comma
   * adds what's typed, Backspace in the empty box removes the last chip.
   * Text left in the box when it loses focus is added too, so pressing
   * Save straight after typing keeps it.
   */
  import { api, type FacetCount } from '$lib/api';
  import Icon from '$lib/components/Icon.svelte';
  import { addTag, freshSuggestions, removeTag, splitTyped, TAG_MAX_LENGTH } from '$lib/library/tags';

  let {
    tags = $bindable([]),
    id,
    placeholder = 'Add a tag'
  }: { tags?: string[]; id: string; placeholder?: string } = $props();

  let text = $state('');
  let found = $state<string[]>([]);
  let open = $state(false);
  let highlighted = $state(-1);
  let lookupTimer: ReturnType<typeof setTimeout> | undefined;
  let lookup = 0;

  const shown = $derived(freshSuggestions(found, tags));
  const listId = $derived(`${id}-suggestions`);

  function lookUp(query: string) {
    clearTimeout(lookupTimer);
    lookupTimer = setTimeout(async () => {
      const mine = ++lookup;
      try {
        const qs = new URLSearchParams({ limit: '20' });
        if (query.trim()) qs.set('q', query.trim());
        const rows = await api.get<FacetCount[]>(`/api/v1/arrangements/tags?${qs}`);
        if (mine === lookup) found = rows.map((row) => row.value);
      } catch {
        if (mine === lookup) found = [];
      }
    }, 150);
  }

  function add(name: string) {
    tags = addTag(tags, name);
    text = '';
    highlighted = -1;
    lookUp('');
  }

  function oninput() {
    const { done, rest } = splitTyped(text);
    if (done.length) {
      tags = done.reduce(addTag, tags);
      text = rest.trimStart();
    }
    open = true;
    highlighted = -1;
    lookUp(text);
  }

  function onkeydown(event: KeyboardEvent) {
    if (event.key === 'ArrowDown' && shown.length) {
      event.preventDefault();
      open = true;
      highlighted = (highlighted + 1) % shown.length;
    } else if (event.key === 'ArrowUp' && shown.length) {
      event.preventDefault();
      highlighted = highlighted <= 0 ? shown.length - 1 : highlighted - 1;
    } else if (event.key === 'Enter') {
      const choice = open && highlighted >= 0 ? shown[highlighted] : text;
      // An empty box lets Enter submit the form as usual.
      if (!choice.trim()) return;
      event.preventDefault();
      add(choice);
    } else if (event.key === 'Escape' && open) {
      event.preventDefault();
      event.stopPropagation();
      open = false;
    } else if (event.key === 'Backspace' && !text && tags.length) {
      tags = tags.slice(0, -1);
    }
  }

  function onfocus() {
    open = true;
    lookUp(text);
  }

  function onblur() {
    open = false;
    if (text.trim()) add(text);
  }
</script>

<div class="relative">
  <div
    class="oc-field focus-within:border-clef-claret flex flex-wrap items-center gap-1.5 min-h-[2.5rem] py-1.5 cursor-text"
    role="presentation"
    onclick={(event) => (event.currentTarget.querySelector('input') as HTMLInputElement | null)?.focus()}
  >
    {#each tags as tag (tag)}
      <span
        class="flex items-center gap-1 rounded-full bg-clef-graphite-700 pl-2.5 pr-1 py-0.5 text-xs text-clef-stone-100"
        data-testid="tag-chip"
      >
        {tag}
        <button
          type="button"
          onclick={(event) => {
            event.stopPropagation();
            tags = removeTag(tags, tag);
          }}
          aria-label="Remove tag {tag}"
          class="rounded-full p-0.5 text-clef-stone-300 hover:text-clef-claret"
        >
          <Icon name="close" class="h-3 w-3" />
        </button>
      </span>
    {/each}
    <input
      {id}
      bind:value={text}
      {oninput}
      {onkeydown}
      {onfocus}
      {onblur}
      maxlength={TAG_MAX_LENGTH * 4}
      placeholder={tags.length ? '' : placeholder}
      autocomplete="off"
      role="combobox"
      aria-expanded={open && shown.length > 0}
      aria-controls={listId}
      aria-autocomplete="list"
      aria-activedescendant={highlighted >= 0 ? `${listId}-${highlighted}` : undefined}
      class="flex-1 min-w-[6rem] bg-transparent outline-none"
      data-testid="tag-input"
    />
  </div>
  {#if open && shown.length}
    <ul
      id={listId}
      role="listbox"
      class="absolute z-20 mt-1 w-full max-h-56 overflow-auto rounded-lg border border-clef-graphite-500 bg-clef-charcoal py-1 text-sm shadow-lg"
    >
      {#each shown as name, i (name)}
        <li
          id="{listId}-{i}"
          role="option"
          aria-selected={i === highlighted}
          class="px-3 py-1.5 cursor-pointer {i === highlighted
            ? 'bg-clef-graphite-700 text-clef-ivory'
            : 'text-clef-stone-300'}"
          onmousedown={(event) => {
            // mousedown, before the box's blur would add the half-typed text.
            event.preventDefault();
            add(name);
          }}
        >
          {name}
        </li>
      {/each}
    </ul>
  {/if}
</div>
