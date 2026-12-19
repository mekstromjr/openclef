<script lang="ts">
  /**
   * Page-turn pedal (openclef#58). Shows what a pressed key does, so a pedal
   * can be checked before a performance, and learns one that sends keys the
   * viewer doesn't use out of the box. Stored on this device only.
   * Also the half-page turn switch (openclef#66), per device the same way.
   */
  import { keyName, learnable, pageTurn, type KeyPress, type Turn } from '$lib/viewer/page-keys';
  import { forgetPedal, learnPedal, pedal } from '$lib/viewer/pedal.svelte';
  import { halfTurns, setHalfTurns } from '$lib/viewer/half-turns.svelte';
  import { setTwoPages, twoPages } from '$lib/viewer/two-pages.svelte';

  let learning = $state<Turn | null>(null);
  let refusal = $state<string | null>(null);
  let last = $state<{ name: string; turn: Turn | null } | null>(null);

  const label = (turn: Turn) => (turn === 'next' ? 'the next page' : 'the previous page');
  const learnedName = (turn: Turn) => {
    const key = pedal.keys[turn];
    return key ? keyName(key.key, key.shift) : null;
  };

  function onKeydown(event: KeyboardEvent) {
    const target = event.target instanceof Element ? event.target : null;
    if (target?.closest('input, textarea, select, [contenteditable]')) return;
    if (learning) {
      event.preventDefault();
      if (event.key === 'Escape') {
        learning = null;
        refusal = null;
        return;
      }
      const result = learnable(event);
      if ('refused' in result) {
        if (result.refused !== 'waiting') refusal = result.refused;
        return;
      }
      learnPedal(learning, result.key);
      last = { name: keyName(result.key.key, result.key.shift), turn: learning };
      learning = null;
      refusal = null;
      return;
    }
    if (event.metaKey || event.ctrlKey || event.altKey || event.repeat) return;
    // Show what the key does in the viewer, without acting on it here.
    const turn = pageTurn(event as KeyPress, pedal.keys);
    // The key still does what it does on this page (scrolls, presses a
    // focused button): only learning takes it over.
    last = { name: keyName(event.key, event.shiftKey), turn: turn === 'held' ? null : turn };
  }
</script>

<svelte:window onkeydown={onKeydown} />

<section class="space-y-3" aria-label="Page-turn pedal">
  <h2 class="text-sm font-medium text-clef-ivory">Page-turn pedal</h2>
  <p class="text-sm text-clef-stone-300">
    Most Bluetooth pedals work as they are: they send the arrow keys, Page Up and Page Down, Space or Enter. Pair the
    pedal with this device, then press it here to check.
  </p>
  <p class="text-sm rounded border border-clef-graphite-500 px-3 py-2" role="status" data-testid="pedal-check">
    {#if learning}
      <span class="text-clef-gold">Press the pedal for {label(learning)}…</span>
      <span class="text-clef-stone-300/70">Escape cancels.</span>
    {:else if last}
      You pressed <span class="text-clef-ivory">{last.name}</span>:
      {#if last.turn}
        it turns to {label(last.turn)}.
      {:else}
        it doesn't turn pages. Use Learn below to teach it.
      {/if}
    {:else}
      <span class="text-clef-stone-300/70">Press the pedal to see what it does.</span>
    {/if}
  </p>
  {#if refusal}<p class="text-sm text-clef-claret">{refusal}</p>{/if}
  <div class="flex flex-wrap items-center gap-2 text-sm">
    {#each ['next', 'previous'] as const as turn (turn)}
      <button
        type="button"
        onclick={(event) => {
          // Off the button, so the pedal's Space or Enter can't press it again.
          (event.currentTarget as HTMLButtonElement).blur();
          refusal = null;
          learning = turn;
        }}
        class="px-3 py-1.5 rounded border border-clef-graphite-500 hover:border-clef-claret"
      >
        Learn {turn === 'next' ? 'next' : 'previous'}{learnedName(turn) ? ` (${learnedName(turn)})` : ''}
      </button>
    {/each}
    {#if pedal.keys.next || pedal.keys.previous}
      <button type="button" onclick={forgetPedal} class="px-3 py-1.5 rounded text-clef-stone-300 hover:text-clef-ivory">
        Forget learned keys
      </button>
    {/if}
  </div>
  <label class="flex items-start gap-2 pt-2 text-sm">
    <input
      type="checkbox"
      checked={halfTurns.on}
      onchange={(event) => setHalfTurns((event.currentTarget as HTMLInputElement).checked)}
      class="mt-0.5"
      data-testid="half-turns"
    />
    <span>
      <span class="text-clef-ivory">Half-page turns</span>
      <span class="block text-clef-stone-300">
        Turning forward first shows the top of the next page above the bottom of this one, so you can read ahead; the
        next turn shows the new page whole. Turning back retraces the steps.
      </span>
    </span>
  </label>
  <label class="flex items-start gap-2 pt-2 text-sm">
    <input
      type="checkbox"
      checked={twoPages.on}
      onchange={(event) => setTwoPages((event.currentTarget as HTMLInputElement).checked)}
      class="mt-0.5"
      data-testid="two-pages"
    />
    <span>
      <span class="text-clef-ivory">Two pages side by side</span>
      <span class="block text-clef-stone-300">
        When the screen is wider than tall, show pages in pairs (1 and 2, then 3 and 4) and turn a pair at a time.
        Half-page turns don't apply while two pages show.
      </span>
    </span>
  </label>
  <p class="text-xs text-clef-stone-300/70">
    Learned keys, half-page turns and two pages are kept on this device only, and stay after signing out.
  </p>
</section>
