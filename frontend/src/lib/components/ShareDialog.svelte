<script lang="ts">
  /**
   * The Share dialog for a piece or a setlist (openclef#84), opened from the
   * Share button at the top of its page.
   *
   * Its owner adds people or groups, removes them, sets what a setlist's
   * audience may do, and answers requests. Anyone else sees how they have
   * access (never who else has it) and can ask the owner to share it with
   * another person.
   */
  import {
    ApiError,
    api,
    type AccessInfo,
    type ArrangementDetail,
    type Group,
    type Person,
    type SetlistShare,
    type SetlistShareCheck,
    type SharePermission,
    type ShareRequest
  } from '$lib/api';
  import Icon from '$lib/components/Icon.svelte';
  import { candidates, heldBackText, reasonText, type Candidate } from '$lib/sharing/dialog';
  import { authState } from '$lib/stores/auth.svelte';

  let {
    open = $bindable(false),
    kind,
    itemId,
    name,
    ownerId,
    onChanged = () => {}
  }: {
    open?: boolean;
    kind: 'piece' | 'setlist';
    itemId: string;
    name: string;
    ownerId: string;
    onChanged?: () => void;
  } = $props();

  let dialog: HTMLDialogElement;
  const isOwner = $derived(authState.user?.id === ownerId);
  const me = $derived(authState.user?.id ?? '');

  // Owner state.
  let people = $state<Person[]>([]);
  let groups = $state<Group[]>([]);
  let pieceGroups = $state<{ id: string; name: string }[]>([]);
  let piecePeople = $state<Person[]>([]);
  let setlistShares = $state<SetlistShare[]>([]);
  let requests = $state<ShareRequest[]>([]);
  let permission = $state<SharePermission>('view');
  let requestPermission = $state<Record<string, SharePermission>>({});
  // A setlist share waiting for "share anyway" after the held-back warning.
  let pending = $state<{ text: string; go: () => Promise<void> } | null>(null);

  // Everyone else.
  let access = $state<AccessInfo | null>(null);
  let asked = $state<string | null>(null);

  let query = $state('');
  let busy = $state(false);
  let error = $state<string | null>(null);

  const shared = $derived({
    users: new Set(kind === 'piece' ? piecePeople.map((p) => p.id) : setlistShares.flatMap((s) => (s.user ? [s.user.id] : []))),
    groups: new Set(kind === 'piece' ? pieceGroups.map((g) => g.id) : setlistShares.flatMap((s) => (s.group ? [s.group.id] : [])))
  });
  const accessCount = $derived(kind === 'piece' ? piecePeople.length + pieceGroups.length : setlistShares.length);
  const ownerName = $derived(access?.owner.username ?? 'The owner');
  const suggestions = $derived(
    isOwner
      ? candidates(people, groups, shared, new Set([ownerId]), query)
      : candidates(people, [], { users: new Set(), groups: new Set() }, new Set([me, ownerId]), query)
  );
  const requestsUrl = $derived(`/api/v1/share-requests?${kind === 'piece' ? 'arrangement_id' : 'setlist_id'}=${itemId}`);
  const setlistSharesUrl = $derived(`/api/v1/setlists/${itemId}/shares`);

  $effect(() => {
    if (open && !dialog.open) {
      dialog.showModal();
      void load();
    }
    if (!open && dialog.open) dialog.close();
  });

  async function load() {
    error = null;
    asked = null;
    pending = null;
    query = '';
    try {
      people = await api.get<Person[]>('/api/v1/people');
      if (isOwner) {
        groups = await api.get<Group[]>('/api/v1/groups');
        await loadShares();
        requests = await api.get<ShareRequest[]>(requestsUrl);
      } else {
        access = await api.get<AccessInfo>(
          kind === 'piece' ? `/api/v1/arrangements/${itemId}/access` : `/api/v1/setlists/${itemId}/access`
        );
      }
    } catch {
      error = "Couldn't load sharing. Check the connection and try again.";
    }
  }

  async function loadShares() {
    if (kind === 'piece') {
      const detail = await api.get<ArrangementDetail>(`/api/v1/arrangements/${itemId}`);
      pieceGroups = detail.groups;
      piecePeople = detail.people;
    } else {
      setlistShares = await api.get<SetlistShare[]>(setlistSharesUrl);
    }
  }

  const MESSAGES: Record<string, string> = {
    already_shared: "It's already shared with them.",
    group_not_found: "You're no longer in that group.",
    user_not_found: 'That person no longer exists.',
    request_not_found: 'Someone already answered that request.'
  };

  async function run(action: () => Promise<void>, failed: string) {
    busy = true;
    error = null;
    try {
      await action();
    } catch (e) {
      error = (e instanceof ApiError && typeof e.detail === 'string' && MESSAGES[e.detail]) || failed;
    } finally {
      busy = false;
    }
  }

  /** Pieces: save the whole set of groups and people. */
  async function savePiece(groupIds: string[], userIds: string[]) {
    const detail = await api.put<ArrangementDetail>(`/api/v1/arrangements/${itemId}/shares`, {
      group_ids: groupIds,
      user_ids: userIds
    });
    pieceGroups = detail.groups;
    piecePeople = detail.people;
    onChanged();
  }

  /** Setlists: warn first when some pieces won't reach this audience. */
  async function shareSetlist(body: Record<string, string>, after: () => Promise<void>) {
    const check = await api.post<SetlistShareCheck>(`${setlistSharesUrl}?dry_run=true`, body);
    const go = async () => {
      await after();
      await loadShares();
      onChanged();
    };
    const warning = heldBackText(check);
    if (warning) pending = { text: warning, go };
    else await go();
  }

  function add(candidate: Candidate) {
    query = '';
    return run(async () => {
      if (kind === 'piece') {
        await savePiece(
          [...pieceGroups.map((g) => g.id), ...(candidate.kind === 'group' ? [candidate.id] : [])],
          [...piecePeople.map((p) => p.id), ...(candidate.kind === 'user' ? [candidate.id] : [])]
        );
      } else {
        const body = { [candidate.kind === 'user' ? 'user_id' : 'group_id']: candidate.id, permission };
        await shareSetlist(body, async () => {
          await api.post(setlistSharesUrl, body);
        });
      }
    }, 'Sharing failed.');
  }

  function removePiece(target: { kind: 'user' | 'group'; id: string; name: string }) {
    if (!confirm(`Stop sharing “${name}” with ${target.name}?`)) return;
    return run(
      () =>
        savePiece(
          pieceGroups.map((g) => g.id).filter((id) => !(target.kind === 'group' && id === target.id)),
          piecePeople.map((p) => p.id).filter((id) => !(target.kind === 'user' && id === target.id))
        ),
      'Removing failed.'
    );
  }

  function removeSetlistShare(share: SetlistShare) {
    const who = share.user?.username ?? share.group?.name ?? '';
    if (!confirm(`Stop sharing with ${who}? They lose the setlist, and pieces they added stop reaching anyone else.`)) return;
    return run(async () => {
      await api.delete(`${setlistSharesUrl}/${share.id}`);
      await loadShares();
      onChanged();
    }, 'Removing failed.');
  }

  function changePermission(share: SetlistShare, next: SharePermission) {
    return run(async () => {
      setlistShares = await api.patch<SetlistShare[]>(`${setlistSharesUrl}/${share.id}`, { permission: next });
    }, 'Saving failed.');
  }

  function approve(request: ShareRequest) {
    return run(async () => {
      const finish = async () => {
        await api.post(`/api/v1/share-requests/${request.id}/approve`, { permission: requestPermission[request.id] ?? 'view' });
        requests = requests.filter((r) => r.id !== request.id);
        await loadShares();
        onChanged();
      };
      if (kind === 'setlist') await shareSetlist({ user_id: request.target.id, permission: requestPermission[request.id] ?? 'view' }, finish);
      else await finish();
    }, 'Approving failed.');
  }

  function decline(request: ShareRequest) {
    return run(async () => {
      await api.post(`/api/v1/share-requests/${request.id}/decline`);
      requests = requests.filter((r) => r.id !== request.id);
    }, 'Declining failed.');
  }

  function ask(candidate: Candidate) {
    query = '';
    return run(async () => {
      await api.post('/api/v1/share-requests', {
        [kind === 'piece' ? 'arrangement_id' : 'setlist_id']: itemId,
        user_id: candidate.id
      });
      asked = candidate.name;
    }, 'Sending the request failed.');
  }

  function close() {
    open = false;
  }
</script>

<dialog
  bind:this={dialog}
  onclose={() => (open = false)}
  class="m-auto w-[min(32rem,calc(100vw-2rem))] rounded-lg border border-clef-graphite-500 bg-clef-charcoal p-0 text-clef-stone-100 backdrop:bg-black/70"
  data-testid="share-dialog"
>
  <div class="space-y-4 p-5 text-sm">
    <header class="flex items-start justify-between gap-3">
      <h2 class="font-serif text-xl">Share “{name}”</h2>
      <button type="button" onclick={close} class="rounded p-1 text-clef-stone-300 hover:text-clef-ivory" aria-label="Close"><Icon name="close" /></button>
    </header>

    <!-- Add someone (owner) or ask the owner (everyone else). -->
    <div class="space-y-2">
      <label for="share-find" class="text-clef-stone-300">
        {isOwner ? 'Add people or groups' : `Ask ${ownerName} to share it with someone`}
      </label>
      <div class="flex flex-wrap gap-2">
        <input
          id="share-find"
          bind:value={query}
          placeholder={isOwner ? 'Name of a person or group' : 'Name of a person'}
          autocomplete="off"
          class="oc-field mt-0 min-w-0 flex-1 basis-48"
          data-testid="share-find"
        />
        {#if isOwner && kind === 'setlist'}
          <select bind:value={permission} aria-label="What they can do" class="rounded border border-clef-graphite-500 bg-clef-graphite-700 px-2">
            <option value="view">Can view</option>
            <option value="contribute">Can edit</option>
          </select>
        {/if}
      </div>
      {#if query.trim()}
        <ul class="max-h-48 overflow-y-auto rounded border border-clef-graphite-500" data-testid="share-suggestions">
          {#each suggestions as candidate (`${candidate.kind}:${candidate.id}`)}
            <li>
              <button
                type="button"
                disabled={busy}
                onclick={() => (isOwner ? add(candidate) : ask(candidate))}
                class="flex w-full items-center justify-between px-3 py-2 text-left hover:bg-clef-graphite-700 disabled:opacity-50"
              >
                <span>{candidate.name}</span>
                <span class="text-xs text-clef-stone-300/70">{candidate.kind === 'group' ? 'Group' : isOwner ? 'Person' : 'Ask'}</span>
              </button>
            </li>
          {:else}
            <li class="px-3 py-2 text-clef-stone-300/70">No one by that name.</li>
          {/each}
        </ul>
      {/if}
      {#if asked}
        <p class="text-clef-stone-100" data-testid="share-asked">Asked. {ownerName} will get a notification to share it with {asked}.</p>
      {/if}
    </div>

    {#if pending}
      <div class="space-y-2 rounded border border-clef-gold/50 p-3" role="alert">
        <p>{pending.text}</p>
        <div class="flex gap-2">
          <button
            type="button"
            disabled={busy}
            onclick={() => {
              const go = pending!.go;
              pending = null;
              return run(go, 'Sharing failed.');
            }}
            class="rounded bg-clef-claret px-3 py-1.5 font-medium text-clef-ivory">Share anyway</button
          >
          <button type="button" onclick={() => (pending = null)} class="rounded px-3 py-1.5 text-clef-stone-300 hover:text-clef-ivory">Cancel</button>
        </div>
      </div>
    {/if}

    {#if isOwner}
      {#if requests.length}
        <section class="space-y-2" data-testid="share-requests">
          <h3 class="text-xs uppercase tracking-wider text-clef-stone-300/60">Requests</h3>
          <ul class="space-y-2">
            {#each requests as request (request.id)}
              <li class="flex flex-wrap items-center justify-between gap-2 rounded bg-clef-graphite-700/60 px-3 py-2">
                <span>
                  {#if request.requester.id === request.target.id}
                    <strong>{request.requester.username}</strong> asks for access
                  {:else}
                    <strong>{request.requester.username}</strong> asks you to share it with <strong>{request.target.username}</strong>
                  {/if}
                </span>
                <span class="flex items-center gap-1">
                  {#if kind === 'setlist'}
                    <select
                      value={requestPermission[request.id] ?? 'view'}
                      onchange={(e) => (requestPermission = { ...requestPermission, [request.id]: e.currentTarget.value as SharePermission })}
                      aria-label="What {request.target.username} can do"
                      class="rounded border border-clef-graphite-500 bg-clef-graphite-700 px-1 py-0.5 text-xs"
                    >
                      <option value="view">Can view</option>
                      <option value="contribute">Can edit</option>
                    </select>
                  {/if}
                  <button type="button" disabled={busy} onclick={() => approve(request)} class="rounded bg-clef-claret px-2.5 py-1 text-xs font-medium text-clef-ivory">Approve</button>
                  <button type="button" disabled={busy} onclick={() => decline(request)} class="rounded px-2.5 py-1 text-xs text-clef-stone-300 hover:text-clef-claret">Decline</button>
                </span>
              </li>
            {/each}
          </ul>
        </section>
      {/if}

      <section class="space-y-2" data-testid="share-access-list">
        <h3 class="text-xs uppercase tracking-wider text-clef-stone-300/60">Who has access</h3>
        <ul class="divide-y divide-clef-graphite-500/60">
          <li class="flex items-center justify-between py-2">
            <span>{authState.user?.username} <span class="text-clef-stone-300/70">(you)</span></span>
            <span class="text-xs text-clef-stone-300/70">Owner</span>
          </li>
          {#if kind === 'piece'}
            {#each pieceGroups as group (group.id)}
              <li class="flex items-center justify-between py-2">
                <span>{group.name} <span class="text-clef-stone-300/70">(group)</span></span>
                <button type="button" disabled={busy} onclick={() => removePiece({ kind: 'group', ...group })} class="text-xs text-clef-stone-300 hover:text-clef-claret">Remove</button>
              </li>
            {/each}
            {#each piecePeople as person (person.id)}
              <li class="flex items-center justify-between py-2">
                <span>{person.username}</span>
                <button type="button" disabled={busy} onclick={() => removePiece({ kind: 'user', id: person.id, name: person.username })} class="text-xs text-clef-stone-300 hover:text-clef-claret">Remove</button>
              </li>
            {/each}
          {:else}
            {#each setlistShares as share (share.id)}
              <li class="flex flex-wrap items-center justify-between gap-2 py-2">
                <span class="min-w-0 break-words">{share.user ? share.user.username : share.group?.name} {#if share.group}<span class="text-clef-stone-300/70">(group)</span>{/if}</span>
                <span class="flex items-center gap-1">
                  <select
                    value={share.permission}
                    disabled={busy}
                    onchange={(e) => changePermission(share, e.currentTarget.value as SharePermission)}
                    aria-label="What {share.user?.username ?? share.group?.name} can do"
                    class="rounded border border-clef-graphite-500 bg-clef-graphite-700 px-1 py-0.5 text-xs"
                  >
                    <option value="view">Can view</option>
                    <option value="contribute">Can edit</option>
                  </select>
                  <button type="button" disabled={busy} onclick={() => removeSetlistShare(share)} class="text-xs text-clef-stone-300 hover:text-clef-claret">Remove</button>
                </span>
              </li>
            {/each}
          {/if}
        </ul>
        {#if !accessCount}<p class="text-xs text-clef-stone-300/70">Not shared with anyone yet.</p>{/if}
        <p class="text-xs text-clef-stone-300/70">
          People you share your whole library with see all your {kind === 'piece' ? 'pieces' : 'setlists'} too.
          <a href="/settings" class="underline hover:text-clef-ivory">Manage in Settings</a>.
          {#if kind === 'setlist'}A setlist shares the pieces on it that you own.{/if}
        </p>
      </section>
    {:else if access}
      <section class="space-y-2" data-testid="share-how">
        <h3 class="text-xs uppercase tracking-wider text-clef-stone-300/60">Your access</h3>
        <p>Owned by <strong>{access.owner.username}</strong>.</p>
        <ul class="list-disc space-y-1 pl-5">
          {#each access.reasons as reason, i (i)}
            <li>{reasonText(reason, access.owner.username, kind)}</li>
          {/each}
        </ul>
      </section>
    {/if}

    {#if error}<p class="text-clef-claret" role="alert">{error}</p>{/if}
  </div>
</dialog>
