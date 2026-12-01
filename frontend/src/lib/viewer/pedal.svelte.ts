/**
 * The page-turn pedal learned on this device (openclef#58). It lives in
 * localStorage, not in the account's settings: a pedal pairs with one
 * device, and it must work when OpenClef starts without a network.
 * Signing out keeps it; it is device setup, not anyone's data.
 */
import { noPedal, type LearnedKey, type PedalKeys, type Turn } from './page-keys';

const KEY = 'openclef.pedal';

function read(): PedalKeys {
  try {
    const raw = typeof localStorage === 'undefined' ? null : localStorage.getItem(KEY);
    return raw ? { ...noPedal(), ...JSON.parse(raw) } : noPedal();
  } catch {
    return noPedal();
  }
}

export const pedal = $state<{ keys: PedalKeys }>({ keys: read() });

function save(keys: PedalKeys) {
  pedal.keys = keys;
  try {
    if (keys.next || keys.previous) localStorage.setItem(KEY, JSON.stringify(keys));
    else localStorage.removeItem(KEY);
  } catch {
    // Storage blocked: the pedal works until the page closes.
  }
}

/** Learn `key` for `turn`. A key can only do one thing, so it is taken
 * off the other turn. */
export function learnPedal(turn: Turn, key: LearnedKey) {
  const other: Turn = turn === 'next' ? 'previous' : 'next';
  const clash = pedal.keys[other];
  const keepOther = clash && !(clash.code === key.code && clash.shift === key.shift) ? clash : null;
  save({ [turn]: key, [other]: keepOther } as PedalKeys);
}

export function forgetPedal() {
  save(noPedal());
}
