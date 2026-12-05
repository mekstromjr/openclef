<script lang="ts" module>
  export type IconName = 'previous' | 'next' | 'play' | 'close' | 'grip';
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
  {:else if name === 'close'}
    <path d="M6 6l12 12M18 6 6 18" />
  {:else if name === 'grip'}
    {#each [6, 12, 18] as y (y)}
      <circle cx="9" cy={y} r="1.5" fill="currentColor" stroke="none" />
      <circle cx="15" cy={y} r="1.5" fill="currentColor" stroke="none" />
    {/each}
  {/if}
</svg>
