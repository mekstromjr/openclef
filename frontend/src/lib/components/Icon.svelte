<script lang="ts" module>
  export type IconName =
    | 'previous' | 'next' | 'play' | 'pause' | 'close' | 'grip' | 'expand' | 'shrink' | 'list' | 'bell' | 'download';
</script>

<script lang="ts">
  /**
   * Small line icons for controls (openclef#73). Characters such as ⏮ ⏭ ▶
   * turn into colour emoji on Apple devices; these follow the text colour
   * everywhere. Decorative: the control carries the accessible name.
   */
  let { name, class: className = 'h-4 w-4' }: { name: IconName; class?: string } = $props();
</script>

<svg
  viewBox="0 0 24 24"
  fill="none"
  stroke="currentColor"
  stroke-width="2"
  stroke-linecap="round"
  stroke-linejoin="round"
  class="inline-block shrink-0 {className}"
  aria-hidden="true"
  data-icon={name}
>
  {#if name === 'previous'}
    <path d="M18 6 10 12l8 6V6Z" fill="currentColor" />
    <path d="M6 5v14" />
  {:else if name === 'next'}
    <path d="M6 6l8 6-8 6V6Z" fill="currentColor" />
    <path d="M18 5v14" />
  {:else if name === 'play'}
    <path d="M8 5l11 7-11 7V5Z" fill="currentColor" />
  {:else if name === 'pause'}
    <path d="M7 5h3.5v14H7zM13.5 5H17v14h-3.5z" fill="currentColor" stroke="none" />
  {:else if name === 'download'}
    <path d="M12 4v11M7 10l5 5 5-5M5 20h14" />
  {:else if name === 'close'}
    <path d="M6 6l12 12M18 6 6 18" />
  {:else if name === 'expand'}
    <path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5" />
  {:else if name === 'shrink'}
    <path d="M9 4v5H4M15 4v5h5M9 20v-5H4M15 20v-5h5" />
  {:else if name === 'bell'}
    <path d="M6 16V11a6 6 0 0 1 12 0v5l1.5 2h-15L6 16Z" />
    <path d="M10 21h4" />
  {:else if name === 'list'}
    <path d="M9 6h11M9 12h11M9 18h11" />
    {#each [6, 12, 18] as y (y)}
      <circle cx="4.5" cy={y} r="1.25" fill="currentColor" stroke="none" />
    {/each}
  {:else if name === 'grip'}
    {#each [6, 12, 18] as y (y)}
      <circle cx="9" cy={y} r="1.5" fill="currentColor" stroke="none" />
      <circle cx="15" cy={y} r="1.5" fill="currentColor" stroke="none" />
    {/each}
  {/if}
</svg>
