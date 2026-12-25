import { getEditorSettings } from "../features/flow-editor/editorSettings";

const isMac = typeof navigator !== "undefined" && /Mac|iPhone|iPad/i.test(navigator.platform);

const KEY_NAMES: Record<string, string> = { enter: "Enter", delete: "Delete", backspace: "Backspace" };

/** «mod+shift+Z» → «Ctrl+Shift+Z» (на Mac — «⌘⇧Z»). Формат как у useHotkeys из @mantine/hooks. */
export function hotkeyLabel(combo: string) {
  const parts = combo.split("+").map((p) => {
    const k = p.toLowerCase();
    if (k === "mod") return isMac ? "⌘" : "Ctrl";
    if (k === "shift") return isMac ? "⇧" : "Shift";
    if (k === "alt") return isMac ? "⌥" : "Alt";
    return KEY_NAMES[k] ?? p.toUpperCase();
  });
  return parts.join(isMac ? "" : "+");
}

/** Подпись для подсказки: «Сохранить (Ctrl+S)»; без клавиш, если подсказки выключены в настройках. */
export function withHotkey(label: string, ...combos: string[]) {
  if (!getEditorSettings().hotkeyHints) return label;
  return `${label} (${combos.map(hotkeyLabel).join(" или ")})`;
}
