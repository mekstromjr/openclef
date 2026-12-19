<script lang="ts">
  /**
   * A setlist's Share dialog (openclef#84, #85), opened from the Share
   * button at the top of its page. The library itself is shared, so only
   * setlists are shared.
   *
   * Its owner adds people or groups (Can view / Can edit), removes them,
   * changes what they can do, and answers requests. Anyone else sees how
   * they have access (never who else has it) and can ask the owner to share
   * it with another person.
   */
  import {
    ApiError,
    api,
    type AccessInfo,
    type Group,
    type Person,
    type SetlistShare,
    type SharePermission,
    type ShareRequest
  } from '$lib/api';
  import Icon from '$lib/components/Icon.svelte';
  import { candidates, reasonText, type Candidate } from '$lib/sharing/dialog';
  import { authState } from '$lib/stores/auth.svelte';
  import Modal from '$lib/components/Modal.svelte';

  let {
    open = $bindable(false),
    setlistId,
    name,
    ownerId,
    onChanged = () => {}
  }: {
    open?: boolean;
    setlistId: string;
    name: string;
    ownerId: string;
    onChanged?: () => void;
  } = $props();

  const isOwner = $derived(authState.user?.id === ownerId);
  const me = $derived(authState.user?.id ?? '');

  // Owner state.
  let people = $state<Person[]>([]);
  let groups = $state<Group[]>([]);
  let shares = $state<SetlistShare[]>([]);
  let requests = $state<ShareRequest[]>([]);
  let permission = $state<SharePermission>('view');
  let requestPermission = $state<Record<string, SharePermission>>({});

  // Everyone else.
  let access = $state<AccessInfo | null>(null);
  let asked = $state<string | null>(null);

  let query = $state('');
  let busy = $state(false);
  let error = $state<string | null>(null);

  const shared = $derived({
    users: new Set(shares.flatMap((s) => (s.user ? [s.user.id] : []))),
    groups: new Set(shares.flatMap((s) => (s.group ? [s.group.id] : [])))
  });
  const ownerName = $derived(access?.owner.username ?? 'The owner');
  const suggestions = $derived(
    isOwner
      ? candidates(people, groups, shared, new Set([ownerId]), query)
      : candidates(people, [], { users: new Set(), groups: new Set() }, new Set([me, ownerId]), query)
  );
  const sharesUrl = $derived(`/api/v1/setlists/${setlistId}/shares`);

  async function load() {
    error = null;
    asked = null;
    query = '';
    try {
      people = await api.get<Person[]>('/api/v1/people');
      if (isOwner) {
        groups = await api.get<Group[]>('/api/v1/groups');
        shares = await api.get<SetlistShare[]>(sharesUrl);
        requests = await api.get<ShareRequest[]>(`/api/v1/share-requests?setlist_id=${setlistId}`);
      } else {
        access = await api.get<AccessInfo>(`/api/v1/setlists/${setlistId}/access`);
      }
    } catch {
      error = "Couldn't load sharing. Check the connection and try again.";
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

  function add(candidate: Candidate) {
    query = '';
    return run(async () => {
      await api.post(sharesUrl, { [candidate.kind === 'user' ? 'user_id' : 'group_id']: candidate.id, permission });
      shares = await api.get<SetlistShare[]>(sharesUrl);
      onChanged();
    }, 'Sharing failed.');
  }

  function remove(share: SetlistShare) {
    const who = share.user?.username ?? share.group?.name ?? '';
    if (!confirm(`Stop sharing “${name}” with ${who}?`)) return;
    return run(async () => {
      await api.delete(`${sharesUrl}/${share.id}`);
      shares = await api.get<SetlistShare[]>(sharesUrl);
      onChanged();
    }, 'Removing failed.');
  }

  function changePermission(share: SetlistShare, next: SharePermission) {
    return run(async () => {
      shares = await api.patch<SetlistShare[]>(`${sharesUrl}/${share.id}`, { permission: next });
    }, 'Saving failed.');
  }

  function approve(request: ShareRequest) {
    return run(async () => {
      await api.post(`/api/v1/share-requests/${request.id}/approve`, {
        permission: requestPermission[request.id] ?? 'view'
      });
      requests = requests.filter((r) => r.id !== request.id);
      shares = await api.get<SetlistShare[]>(sharesUrl);
      onChanged();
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
      await api.post('/api/v1/share-requests', { setlist_id: setlistId, user_id: candidate.id });
      asked = candidate.name;
    }, 'Sending the request failed.');
  }
</script>

<Modal
  {open}
  width="w-[min(32rem,calc(100vw-2rem))]"
  onopen={() => void load()}
  onclose={() => (open = false)}
  data-testid="share-dialog"
>
  <div class="space-y-4 p-5 text-sm">
    <header class="flex items-start justify-between gap-3">
      <h2 class="font-serif text-xl">Share “{name}”</h2>
      <button
        type="button"
        onclick={() => (open = false)}
        class="rounded p-1 text-clef-stone-300 hover:text-clef-ivory"
        aria-label="Close"
      >
        <Icon name="close" />
      </button>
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
        {#if isOwner}
          <select
            bind:value={permission}
            aria-label="What they can do"
            class="rounded border border-clef-graphite-500 bg-clef-graphite-700 px-2"
          >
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
                <span class="text-xs text-clef-stone-300/70">
                  {candidate.kind === 'group' ? 'Group' : isOwner ? 'Person' : 'Ask'}
                </span>
              </button>
            </li>
          {:else}
            <li class="px-3 py-2 text-clef-stone-300/70">No one by that name.</li>
          {/each}
        </ul>
      {/if}
      {#if asked}
        <p class="text-clef-stone-100" data-testid="share-asked">
          Asked. {ownerName} will get a notification to share it with {asked}.
        </p>
      {/if}
    </div>

    {#if isOwner}
      {#if requests.length}
        <section class="space-y-2" data-testid="share-requests">
          <h3 class="text-xs uppercase tracking-wider text-clef-stone-300/60">Requests</h3>
          <ul class="space-y-2">
            {#each requests as request (request.id)}
              <li class="flex flex-wrap items-center justify-between gap-2 rounded bg-clef-graphite-700/60 px-3 py-2">
                <span>
                  <strong>{request.requester.username}</strong> asks you to share it with
                  <strong>{request.target.username}</strong>
                </span>
                <span class="flex items-center gap-1">
                  <select
                    value={requestPermission[request.id] ?? 'view'}
                    onchange={(e) =>
                      (requestPermission = {
                        ...requestPermission,
                        [request.id]: e.currentTarget.value as SharePermission
                      })}
                    aria-label="What {request.target.username} can do"
                    class="rounded border border-clef-graphite-500 bg-clef-graphite-700 px-1 py-0.5 text-xs"
                  >
                    <option value="view">Can view</option>
                    <option value="contribute">Can edit</option>
                  </select>
                  <button
                    type="button"
                    disabled={busy}
                    onclick={() => approve(request)}
                    class="rounded bg-clef-claret px-2.5 py-1 text-xs font-medium text-clef-ivory"
                  >
                    Approve
                  </button>
                  <button
                    type="button"
                    disabled={busy}
                    onclick={() => decline(request)}
                    class="rounded px-2.5 py-1 text-xs text-clef-stone-300 hover:text-clef-claret"
                  >
                    Decline
                  </button>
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
          {#each shares as share (share.id)}
            <li class="flex flex-wrap items-center justify-between gap-2 py-2">
              <span class="min-w-0 break-words">
                {share.user ? share.user.username : share.group?.name}
                {#if share.group}<span class="text-clef-stone-300/70">(group)</span>{/if}
              </span>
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
                <button
                  type="button"
                  disabled={busy}
                  onclick={() => remove(share)}
                  class="text-xs text-clef-stone-300 hover:text-clef-claret"
                >
                  Remove
                </button>
              </span>
            </li>
          {/each}
        </ul>
        {#if !shares.length}<p class="text-xs text-clef-stone-300/70">Not shared with anyone yet.</p>{/if}
        <p class="text-xs text-clef-stone-300/70">
          Everyone it's shared with can play every piece on it. <strong>Can edit</strong> also lets them add pieces and change
          the order.
        </p>
      </section>
    {:else if access}
      <section class="space-y-2" data-testid="share-how">
        <h3 class="text-xs uppercase tracking-wider text-clef-stone-300/60">Your access</h3>
        <p>Owned by <strong>{access.owner.username}</strong>.</p>
        <ul class="list-disc space-y-1 pl-5">
          {#each access.reasons as reason, i (i)}
            <li>{reasonText(reason, access.owner.username)}</li>
          {/each}
        </ul>
      </section>
    {/if}

    {#if error}<p class="text-clef-claret" role="alert">{error}</p>{/if}
  </div>
</Modal>
