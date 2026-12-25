import { useSyncExternalStore } from "react";
import { readStorage, writeStorage } from "../../lib/storage";

/** Настройки редактора из «Настроек»; хранятся в этом браузере. */
export type EditorSettings = {
  /** Блоки встают по сетке 20px. */
  snapToGrid: boolean;
  /** Мини-карта в углу холста. */
  minimap: boolean;
  /** Связи: плавные кривые или ломаные под прямым углом. */
  edgeStyle: "smooth" | "step";
  /** Горячие клавиши в подсказках кнопок и шпаргалка в панели. */
  hotkeyHints: boolean;
  /** Поля настроек показывают шаблоны {{ n1.… }} строкой, а не чипами. */
  templatesAsCode: boolean;
};

export const DEFAULT_EDITOR_SETTINGS: EditorSettings = {
  snapToGrid: false,
  minimap: true,
  edgeStyle: "smooth",
  hotkeyHints: true,
  templatesAsCode: false,
};

const KEY = "af.editor.settings";
const listeners = new Set<() => void>();
let cache: EditorSettings | null = null;

function read(): EditorSettings {
  if (cache) return cache;
  try {
    cache = {
      ...DEFAULT_EDITOR_SETTINGS,
      ...(JSON.parse(readStorage(KEY) ?? "{}") as Partial<EditorSettings>),
    };
  } catch {
    cache = DEFAULT_EDITOR_SETTINGS;
  }
  return cache;
}

/** Текущие настройки вне React (подсказки клавиш в withHotkey). */
export const getEditorSettings = (): EditorSettings => read();

export function setEditorSettings(patch: Partial<EditorSettings>) {
  cache = { ...read(), ...patch };
  writeStorage(KEY, JSON.stringify(cache));
  listeners.forEach((l) => l());
}

export function useEditorSettings(): EditorSettings {
  return useSyncExternalStore(
    (l) => {
      listeners.add(l);
      return () => listeners.delete(l);
    },
    read,
    read,
  );
}
