import js from '@eslint/js';
import prettier from 'eslint-config-prettier';
import svelte from 'eslint-plugin-svelte';
import globals from 'globals';
import ts from 'typescript-eslint';
import svelteConfig from './svelte.config.js';

export default ts.config(
  js.configs.recommended,
  ...ts.configs.recommended,
  ...svelte.configs.recommended,
  prettier,
  ...svelte.configs.prettier,
  {
    languageOptions: { globals: { ...globals.browser, ...globals.node } }
  },
  {
    files: ['**/*.svelte', '**/*.svelte.ts', '**/*.svelte.js'],
    languageOptions: {
      parserOptions: { projectService: true, extraFileExtensions: ['.svelte'], parser: ts.parser, svelteConfig }
    }
  },
  {
    rules: {
      // Unused names are an error, except ones marked unused with a leading underscore.
      '@typescript-eslint/no-unused-vars': ['error', { argsIgnorePattern: '^_', varsIgnorePattern: '^_' }],
      // The app is served at the site root (no paths.base), so links and
      // goto() need no resolve().
      'svelte/no-navigation-without-resolve': 'off',
      // Plain Map/Set/URLSearchParams/URL/Date are used on purpose: local
      // builders and caches (drawn pages, the standby pool) that must not
      // trigger updates. Reactive state is $state.
      'svelte/prefer-svelte-reactivity': 'off',
      // String literals in mustaches keep spaces next to blocks and escape
      // braces in attributes, e.g. pattern="\d{'{'}1,4{'}'}".
      'svelte/no-useless-mustaches': 'off'
    }
  },
  {
    ignores: ['.svelte-kit/', 'build/', 'static/pdfjs/', 'static/midi/', 'src/routes/docs/**/*.md']
  }
);
