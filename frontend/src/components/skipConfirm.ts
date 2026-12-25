import { readStorage, writeStorage } from "../lib/storage";

/** «Не спрашивать 30 минут» — на столько отключается подтверждение. */
export const SKIP_CONFIRM_MS = 30 * 60_000;

/** Ключ для удаления блоков в редакторе. */
export const DELETE_BLOCK_SKIP_KEY = "delete-block";

const storageKey = (key: string) => `af.skipConfirm.${key}`;

/** Снова спрашивать подтверждение действия `key`. */
export function resetConfirmSkip(key: string) {
  writeStorage(storageKey(key), null);
}

/** true, если подтверждение действия `key` отключено и срок ещё не истёк. */
export function isConfirmSkipped(key: string, now = Date.now()): boolean {
  const until = Number(readStorage(storageKey(key)));
  if (!Number.isFinite(until) || until <= now) {
    if (until) writeStorage(storageKey(key), null);
    return false;
  }
  return true;
}

/** Не спрашивать подтверждение действия `key` в течение `ms`. */
export function skipConfirmFor(key: string, ms = SKIP_CONFIRM_MS, now = Date.now()) {
  writeStorage(storageKey(key), String(now + ms));
}
