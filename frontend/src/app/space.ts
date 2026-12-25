import { useSyncExternalStore } from "react";
import { readStorage, writeStorage } from "../lib/storage";

/**
 * Пространство: «Личное» (null) или группа (её id). Списки автоматизаций и запусков,
 * создание автоматизации и подключения работают в выбранном пространстве.
 */
const KEY = "af.space";
const listeners = new Set<() => void>();

export function getSpace(): string | null {
  return readStorage(KEY) || null;
}

export function setSpace(groupId: string | null) {
  if (getSpace() === groupId) return;
  writeStorage(KEY, groupId);
  listeners.forEach((l) => l());
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

export function useSpace(): string | null {
  return useSyncExternalStore(subscribe, getSpace, () => null);
}
