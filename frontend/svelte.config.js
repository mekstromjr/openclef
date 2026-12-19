import adapter from '@sveltejs/adapter-static';
import { vitePreprocess } from '@sveltejs/vite-plugin-svelte';
import { mdsvex } from 'mdsvex';

/** @type {import('@sveltejs/kit').Config} */
const config = {
  // .md files are treated as SvelteKit modules so docs pages can live as
  // `src/routes/docs/**/+page.md`. mdsvex compiles them to Svelte
  // components at build time; frontmatter is exposed via the component's
  // metadata for the search index.
  extensions: ['.svelte', '.md'],
  preprocess: [
    vitePreprocess(),
    mdsvex({
      extensions: ['.md']
    })
  ],
  kit: {
    // Adapter-static with SPA fallback, so deep links such as
    // /setlists/<id> load the app instead of a 404. The Python backend
    // serves index.html as its catch-all; this fallback makes the build
    // emit one.
    adapter: adapter({
      fallback: 'index.html',
      strict: false
    })
  }
};

export default config;
