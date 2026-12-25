import { Kbd, Text } from "@mantine/core";
import { hotkeyLabel } from "../lib/hotkeys";

const HOTKEYS: [string, string][] = [
  ["mod+Z", "Отменить"],
  ["mod+shift+Z", "Повторить"],
  ["mod+C", "Копировать блоки"],
  ["mod+V", "Вставить"],
  ["mod+D", "Дублировать"],
  ["Delete", "Удалить выделенное"],
  ["mod+S", "Сохранить сейчас"],
  ["mod+Enter", "Тестовый запуск"],
  ["shift+L", "Выровнять схему"],
];

/** Шпаргалка горячих клавиш редактора. */
export function HotkeyList() {
  return (
    <div className="af-hotkeys">
      {HOTKEYS.map(([combo, what]) => (
        <div key={combo} className="af-hotkeys__row">
          <Text size="xs" c="dimmed">
            {what}
          </Text>
          <Kbd size="xs">{hotkeyLabel(combo)}</Kbd>
        </div>
      ))}
    </div>
  );
}
