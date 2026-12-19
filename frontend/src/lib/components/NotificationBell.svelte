<script lang="ts">
  /**
   * The notifications bell (openclef#83), left of the account name. A red
   * dot while anything is unread or a new release is out. Opening it
   * marks what it shows as read; entries stay until dismissed or cleared.
   */
  import { updated } from '$app/state';
  import Icon from '$lib/components/Icon.svelte';
  import { ago, describe } from '$lib/notifications/describe';
  import { inbox } from '$lib/notifications/inbox.svelte';
  import { authState } from '$lib/stores/auth.svelte';

  let open = $state(false);
  let now = $state(Date.now());

  // Poll while signed in and online; stop (and forget) otherwise.
  $effect(() => {
    if (authState.user && !authState.offline) {
      inbox.start();
      return () => inbox.stop();
    }
    inbox.forget();
  });

  async function toggle(event: MouseEvent) {
    event.stopPropagation();
    open = !open;
    if (open) {
      now = Date.now();
      await inbox.open();
    }
  }
</script>

<svelte:window onclick={() => (open = false)} onkeydown={(event) => event.key === 'Escape' && open && (open = false)} />
<svelte:document onvisibilitychange={() => document.visibilityState === 'visible' && void inbox.refresh()} />

{#if authState.user}
  <div class="relative">
    <button
      type="button"
      onclick={toggle}
      class="relative rounded p-2 max-sm:p-3 text-clef-stone-300 hover:bg-clef-graphite-700 hover:text-clef-ivory"
      aria-label={inbox.dot ? 'Notifications (new)' : 'Notifications'}
      aria-expanded={open}
      data-testid="bell"
    >
      <Icon name="bell" class="h-5 w-5" />
      {#if inbox.dot}
        <span
          class="absolute right-1.5 top-1.5 h-2.5 w-2.5 rounded-full bg-red-500 ring-2 ring-clef-charcoal"
          data-testid="bell-dot"
        ></span>
      {/if}
    </button>

    {#if open}
      <!-- On a phone the bell isn't at the screen's edge (the name is to its
           right), so the panel spans the screen under the header there;
           from sm up it hangs from the bell's right edge. The click only
           keeps the window's close-on-click away. -->
      <!-- svelte-ignore a11y_click_events_have_key_events -->
      <div
        class="fixed inset-x-3 top-14 sm:absolute sm:inset-x-auto sm:top-auto sm:right-0 sm:mt-1 sm:w-[24rem] rounded-md border border-clef-graphite-500 bg-clef-graphite-700 shadow-lg z-50"
        onclick={(event) => event.stopPropagation()}
        role="dialog"
        tabindex="-1"
        aria-label="Notifications"
        data-testid="notifications"
      >
        <div class="flex items-center justify-between border-b border-clef-graphite-500 px-3 py-2">
          <h2 class="text-sm font-medium">Notifications</h2>
          {#if inbox.items.length}
            <button
              type="button"
              onclick={() => inbox.clearAll()}
              class="text-xs text-clef-stone-300 hover:text-clef-ivory"
              data-testid="clear-all"
            >
              Clear all
            </button>
          {/if}
        </div>

        {#if updated.current}
          <div
            class="flex items-center justify-between gap-3 border-b border-clef-graphite-500 bg-clef-claret/15 px-3 py-2 text-sm"
            data-testid="update-notice"
          >
            <span>OpenClef was updated. Reload to use the new version.</span>
            <button
              type="button"
              onclick={() => location.reload()}
              class="shrink-0 rounded bg-clef-claret px-2.5 py-1 text-xs font-medium text-clef-ivory"
            >
              Reload
            </button>
          </div>
        {/if}

        <ul class="max-h-[min(28rem,70vh)] overflow-y-auto">
          {#each inbox.items as item (item.id)}
            {const said = $derived(describe(item))}
            <li
              class="group flex items-start gap-2 border-b border-clef-graphite-500/60 px-3 py-2.5 text-sm last:border-b-0"
              data-testid="notification"
            >
              <span
                class="mt-1.5 h-2 w-2 shrink-0 rounded-full {item.read ? 'bg-transparent' : 'bg-red-500'}"
                aria-hidden="true"
              ></span>
              <div class="min-w-0 flex-1">
                {#if said.href}
                  <a
                    href={said.href}
                    onclick={() => (open = false)}
                    class="text-clef-stone-100 hover:text-clef-ivory hover:underline"
                  >
                    {said.text}
                  </a>
                {:else}
                  <span class="text-clef-stone-100">{said.text}</span>
                {/if}
                <p class="text-xs text-clef-stone-300/70">{ago(item.created_at, now)}</p>
              </div>
              <button
                type="button"
                onclick={() => inbox.dismiss(item.id)}
                class="shrink-0 rounded p-1 text-clef-stone-300/70 hover:text-clef-claret"
                aria-label="Dismiss: {said.text}"
              >
                <Icon name="close" class="h-3.5 w-3.5" />
              </button>
            </li>
          {:else}
            <li class="px-3 py-6 text-center text-sm text-clef-stone-300/70">
              {inbox.loading ? 'Loading…' : inbox.failed ? "Couldn't load notifications." : 'Nothing new.'}
            </li>
          {/each}
        </ul>
        {#if inbox.total > inbox.items.length}
          <p class="border-t border-clef-graphite-500 px-3 py-1.5 text-xs text-clef-stone-300/70">
            Showing the newest {inbox.items.length} of {inbox.total}. Clear all clears these and older ones.
          </p>
        {/if}
      </div>
    {/if}
  </div>
{/if}
