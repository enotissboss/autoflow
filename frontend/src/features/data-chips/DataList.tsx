import { Anchor, Group, ScrollArea, Stack, Text } from "@mantine/core";
import { useEffect, useRef } from "react";
import type { DataKind, TemplateOption } from "../flow-editor/templates";

const KIND_HINT: Record<Exclude<DataKind, null>, string> = {
  file: "Показаны только фото и файлы",
  chat: "Показаны только ID чатов",
  message: "Показаны только ID сообщений",
  user: "Показаны только ID людей",
};

type Props = {
  /** Все варианты узла: нужны, чтобы понять, почему список пуст. */
  options: TemplateOption[];
  items: TemplateOption[];
  kind: DataKind;
  showAll: boolean;
  onShowAll: () => void;
  query: string;
  /** Подсвеченный вариант (стрелки на клавиатуре); -1 — нет. */
  active: number;
  onActive?: (index: number) => void;
  onPick: (option: TemplateOption) => void;
};

/** Список «Данные из прошлых блоков»: группы по блокам, русские названия, пример значения справа. */
export function DataList({
  options,
  items,
  kind,
  showAll,
  onShowAll,
  query,
  active,
  onActive,
  onPick,
}: Props) {
  const list = useRef<HTMLDivElement>(null);
  useEffect(() => {
    list.current?.querySelector("[data-active]")?.scrollIntoView?.({ block: "nearest" });
  }, [active]);

  if (options.length === 0)
    return (
      <Text size="xs" c="dimmed" p="xs" maw={260}>
        Соедините этот блок с предыдущими, чтобы вставить их данные.
      </Text>
    );

  const filtered = kind && !showAll;
  const groups = [...new Set(items.map((o) => o.nodeId))];
  return (
    <Stack gap={0} miw={260} maw={380}>
      {filtered && (
        <Group gap={6} px="xs" py={4} justify="space-between" wrap="nowrap">
          <Text size="xs" c="dimmed">
            {KIND_HINT[kind]}
          </Text>
          <Anchor component="button" type="button" size="xs" onClick={onShowAll}>
            Показать все
          </Anchor>
        </Group>
      )}
      {items.length === 0 ? (
        <Text size="xs" c="dimmed" p="xs">
          {query.trim() ? "Ничего не найдено" : "В прошлых блоках нет подходящих данных"}
        </Text>
      ) : (
        <ScrollArea.Autosize mah={300} type="auto">
          <div ref={list} role="listbox" aria-label="Данные из прошлых блоков">
            {groups.map((nodeId) => {
              const groupItems = items.filter((o) => o.nodeId === nodeId);
              return (
                <div key={nodeId} role="group" aria-label={groupItems[0].group}>
                  <Text size="xs" fw={600} c="dimmed" px="xs" pt={6} pb={2}>
                    {groupItems[0].blockIcon} {groupItems[0].group}
                  </Text>
                  {groupItems.map((o) => {
                    const index = items.indexOf(o);
                    return (
                      <div
                        key={o.value}
                        role="option"
                        aria-selected={index === active}
                        data-active={index === active || undefined}
                        className="aa-data-item"
                        title={o.value}
                        onMouseEnter={() => onActive?.(index)}
                        onClick={() => onPick(o)}
                      >
                        <span className="aa-data-item__icon">{o.icon}</span>
                        <Text size="sm" className="aa-data-item__label" truncate>
                          {o.label}
                        </Text>
                        {o.sample !== undefined && (
                          <Text size="xs" c="dimmed" className="aa-data-item__sample" truncate>
                            {o.sample}
                          </Text>
                        )}
                      </div>
                    );
                  })}
                </div>
              );
            })}
          </div>
        </ScrollArea.Autosize>
      )}
    </Stack>
  );
}
