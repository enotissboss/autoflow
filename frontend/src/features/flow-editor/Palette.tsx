import { CloseButton, Stack, Text, TextInput, Tooltip, UnstyledButton } from "@mantine/core";
import { useState } from "react";
import type { BlockDefinition } from "../../api/types";
import { Icon } from "../../components/Icon";
import { readStorage, writeStorage } from "../../lib/storage";
import { blockDocsPath } from "../../site/blockDocs";
import { GROUPS, HIDDEN_IN_PALETTE, NOTE_TYPE, hintOf, matchesQuery, metaOf, type GroupId } from "./blockMeta";
import { familyOf, type Family } from "./families";

export const DND_TYPE = "application/x-autocontrol-block";

const OPEN_KEY = "af.palette.open";

/** Что нужно блоку для работы — подсказка у значка ключа. */
const NEEDS: Record<string, string> = {
  telegram_bot: "Нужен бот",
  telegram: "Нужен бот или аккаунт Telegram",
  telegram_user: "Нужен аккаунт Telegram",
  jira: "Нужна Jira",
  api_key: "Можно с API-ключом",
  email: "Нужна почта",
  bitrix24: "Нужен Bitrix24",
  notion: "Нужен Notion",
  amocrm: "Нужен amoCRM",
  yandex_metrika: "Нужна Яндекс.Метрика",
  google_service_account: "Нужен аккаунт Google",
  openrouter: "Нужен ключ OpenRouter",
};

const NOTE_DESCRIPTION = "Текст на холсте для себя: не выполняется и не соединяется";
const NOTE_WORDS = ["заметка", "стикер", "комментарий", "текст на холсте"];

function readList(key: string): string[] {
  try {
    const v: unknown = JSON.parse(readStorage(key) ?? "[]");
    return Array.isArray(v) ? v.filter((x): x is string => typeof x === "string") : [];
  } catch {
    return [];
  }
}

/**
 * Палитра: 8 групп, по умолчанию свёрнуты (на пустой схеме раскрыта «Запуск»), раскрытые запоминаются.
 * Поиск раскрывает группы с совпадениями и прячет пустые; очистка возвращает прежние.
 * У блока только название: описание — подсказкой при наведении (список короче). У блоков, чьё
 * название не говорит точно, что они делают (`hintOf`), — значок «i» и всплывающее поле с описанием.
 * Блоки перетаскиваются на холст или добавляются кликом.
 * Блоки одного семейства («Telegram», «Google Таблица») — одним пунктом: клик раскрывает его действия,
 * поиск находит и действия («переслать» → «Telegram» с «Переслать сообщение»).
 */
export function Palette({
  blocks,
  hasTrigger,
  triggersFull = false,
  empty = false,
  onAdd,
  onAddNote,
}: {
  blocks: BlockDefinition[];
  /** На схеме уже есть триггер — второй добавить нельзя. */
  hasTrigger: boolean;
  /** Триггеров уже MAX_TRIGGERS — новые не добавить. */
  triggersFull?: boolean;
  /** Схема пустая — «Запуск» раскрыта сама: без триггера не начать. */
  empty?: boolean;
  onAdd: (b: BlockDefinition) => void;
  /** Заметка на холсте (группа «Служебные»). */
  onAddNote?: () => void;
}) {
  const [search, setSearch] = useState("");
  const [open, setOpen] = useState<Set<string>>(() => new Set(readList(OPEN_KEY)));
  const [openFamilies, setOpenFamilies] = useState<Set<string>>(() => new Set());
  const q = search.trim().toLowerCase();

  const toggle = (id: GroupId) =>
    setOpen((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      writeStorage(OPEN_KEY, JSON.stringify([...next]));
      return next;
    });

  const visible = blocks.filter((b) => !HIDDEN_IN_PALETTE.has(b.type));
  // Пункт палитры — семейство (его действия) или отдельный блок.
  type Entry = { family: Family; actions: BlockDefinition[] } | { block: BlockDefinition };
  const familyEntries = new Map<string, { family: Family; actions: BlockDefinition[] }>();
  const entries: { group: GroupId; entry: Entry }[] = [];
  for (const b of visible) {
    const place = familyOf(b.type);
    if (!place) {
      if (matchesQuery(b, q)) entries.push({ group: metaOf(b).group, entry: { block: b } });
      continue;
    }
    // «По списку» — переключатель в настройках, а не отдельное действие.
    if (place.each) continue;
    const familyHit = !!q && place.family.title.toLowerCase().includes(q);
    if (!familyHit && !matchesQuery(b, q)) continue;
    let e = familyEntries.get(place.family.id);
    if (!e) {
      e = { family: place.family, actions: [] };
      familyEntries.set(place.family.id, e);
      entries.push({ group: place.family.group, entry: e });
    }
    e.actions.push(b);
  }
  // Действия — в порядке семейства, а не каталога.
  for (const e of familyEntries.values()) {
    const order = e.family.actions.map((x) => x.type);
    e.actions.sort((x, y) => order.indexOf(x.type) - order.indexOf(y.type));
  }
  const noteFound = !!onAddNote && (!q || NOTE_WORDS.some((s) => s.includes(q)));
  const byGroup = new Map<GroupId, Entry[]>();
  for (const { group, entry } of entries) byGroup.set(group, [...(byGroup.get(group) ?? []), entry]);

  const toggleFamily = (id: string) =>
    setOpenFamilies((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });

  const item = (b: BlockDefinition, label: string = b.title, nested = false) => {
    const disabled = triggersFull && b.category === "trigger";
    const meta = metaOf(b);
    const hint = disabled ? "" : hintOf(b);
    const button = (
      <UnstyledButton
        className={`aa-palette-item aa-palette-item--${b.category}`}
        data-disabled={disabled || undefined}
        draggable={!disabled}
        onDragStart={(e) => {
          e.dataTransfer.setData(DND_TYPE, b.type);
          e.dataTransfer.effectAllowed = "move";
        }}
        onClick={() => !disabled && onAdd(b)}
        aria-disabled={disabled}
        // Описание с «i» — всплывающим полем, остальные — обычной подсказкой браузера.
        title={disabled || hint ? undefined : b.description}
        aria-description={hint || undefined}
      >
        <span className={`aa-shape-icon aa-shape-icon--${meta.shape}`} aria-hidden />
        <span className="aa-palette-item__body">
          <Text size="sm" fw={500} component="span" display="block">
            {label}
            {hint && (
              <span className="aa-palette-item__hint" aria-hidden>
                i
              </span>
            )}
            {!nested && b.credential_type && (
              <span className="aa-palette-item__key" title={NEEDS[b.credential_type] ?? "Нужно подключение"}>
                {" "}
                🔑
              </span>
            )}
          </Text>
        </span>
      </UnstyledButton>
    );
    return (
      <Tooltip
        key={b.type}
        label="Триггеров уже 10 — больше добавить нельзя"
        disabled={!disabled}
        position="right"
      >
        <div className={`aa-palette-row${nested ? " aa-palette-row--action" : ""}`}>
          {hint ? (
            <Tooltip
              label={hint}
              multiline
              w={280}
              position="right"
              withArrow
              openDelay={250}
              events={{ hover: true, focus: true, touch: true }}
              classNames={{ tooltip: "aa-palette-hint" }}
            >
              {button}
            </Tooltip>
          ) : (
            button
          )}
          {/* Справка по блоку в Docs (ТЗ «удобство», п. 7) — в новой вкладке, редактор остаётся. */}
          <a
            className="aa-palette-help"
            href={blockDocsPath(b)}
            target="_blank"
            rel="noopener"
            aria-label={`Справка: ${label}`}
            title="Справка по блоку"
          >
            ?
          </a>
        </div>
      </Tooltip>
    );
  };

  const familyItem = ({ family, actions }: { family: Family; actions: BlockDefinition[] }) => {
    const first = actions[0];
    const disabled = triggersFull && first.category === "trigger";
    // Поиск по действию показывает найденные действия даже по одному: видно, что именно нашлось.
    const byAction = !!q && !family.title.toLowerCase().includes(q);
    const listed = actions.length > 1 || byAction;
    const expanded = byAction || openFamilies.has(family.id);
    const meta = metaOf(first);
    return (
      <div key={family.id} className="aa-palette-family">
        <div className="aa-palette-row">
          <UnstyledButton
            className={`aa-palette-item aa-palette-item--${first.category}`}
            data-disabled={disabled || undefined}
            draggable={!disabled}
            onDragStart={(e) => {
              e.dataTransfer.setData(DND_TYPE, first.type);
              e.dataTransfer.effectAllowed = "move";
            }}
            onClick={() => (listed ? toggleFamily(family.id) : !disabled && onAdd(first))}
            aria-expanded={listed ? expanded : undefined}
            title={family.description}
          >
            <span className={`aa-shape-icon aa-shape-icon--${meta.shape}`} aria-hidden />
            <span className="aa-palette-item__body">
              <Text size="sm" fw={500} component="span" display="block">
                {family.title}
                {first.credential_type && (
                  <span
                    className="aa-palette-item__key"
                    title={NEEDS[first.credential_type] ?? "Нужно подключение"}
                  >
                    {" "}
                    🔑
                  </span>
                )}
              </Text>
            </span>
            {listed && (
              <span className="aa-palette-family__count" data-open={expanded || undefined}>
                {actions.length} ›
              </span>
            )}
          </UnstyledButton>
        </div>
        {expanded && listed && (
          <Stack gap={2} mt={2} className="aa-palette-family__actions">
            {actions.map((b) => item(b, familyOf(b.type)?.action.title ?? b.title, true))}
          </Stack>
        )}
      </div>
    );
  };

  const entryItem = (e: Entry) => ("family" in e ? familyItem(e) : item(e.block));

  const noteItem = (
    <UnstyledButton
      key={NOTE_TYPE}
      className="aa-palette-item aa-palette-item--note"
      draggable
      onDragStart={(e) => {
        e.dataTransfer.setData(DND_TYPE, NOTE_TYPE);
        e.dataTransfer.effectAllowed = "move";
      }}
      onClick={() => onAddNote?.()}
      title={NOTE_DESCRIPTION}
    >
      <span className="aa-shape-icon aa-shape-icon--note" aria-hidden />
      <span className="aa-palette-item__body">
        <Text size="sm" fw={500} component="span" display="block">
          Заметка
        </Text>
      </span>
    </UnstyledButton>
  );

  const countOf = (id: GroupId) => (byGroup.get(id)?.length ?? 0) + (id === "service" && noteFound ? 1 : 0);
  const visibleGroups = GROUPS.filter((g) => countOf(g.id) > 0);

  return (
    <Stack gap="xs" p="sm">
      <TextInput
        size="xs"
        placeholder="Найти блок"
        aria-label="Найти блок"
        value={search}
        onChange={(e) => setSearch(e.currentTarget.value)}
        rightSection={
          search ? <CloseButton size="xs" aria-label="Очистить" onClick={() => setSearch("")} /> : null
        }
      />
      {visibleGroups.length === 0 && (
        <Text size="sm" c="dimmed">
          Ничего не найдено
        </Text>
      )}
      {visibleGroups.map((g) => {
        const items = byGroup.get(g.id) ?? [];
        const isOpen = q ? true : open.has(g.id) || (g.id === "start" && empty && !hasTrigger);
        const grey = g.id === "start" && triggersFull;
        return (
          <div key={g.id} className="aa-palette-group" data-grey={grey || undefined}>
            <UnstyledButton
              className="aa-palette-group__head"
              onClick={() => !q && toggle(g.id)}
              aria-expanded={isOpen}
            >
              <Icon name={g.icon} size={16} className="aa-palette-group__icon" />
              <Text size="sm" fw={600} component="span" style={{ flex: 1 }}>
                {g.title} · {countOf(g.id)}
              </Text>
              <span className="aa-palette-group__chevron" data-open={isOpen || undefined} aria-hidden>
                ›
              </span>
            </UnstyledButton>
            {grey && (
              <Text size="xs" c="dimmed" px={4}>
                Триггеров уже 10 — больше нельзя
              </Text>
            )}
            {isOpen && (
              <Stack gap={4} mt={4}>
                {items.map(entryItem)}
                {g.id === "service" && noteFound && noteItem}
              </Stack>
            )}
          </div>
        );
      })}
    </Stack>
  );
}
