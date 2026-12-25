import { Alert, Button, CloseButton, Group, Select, Stack, Text, TextInput } from "@mantine/core";
import type { FieldProps } from "@rjsf/utils";
import { useMemo, useState } from "react";
import { useExecutionDetails, useExecutions } from "../../api/queries/executions";
import { parseChatId, uniqueChats, type KnownChat } from "./chatIds";
import type { SettingsFormContext } from "./widgets";

type Mode = "all" | "only" | "except";

/** Сколько последних запусков смотреть, чтобы подсказать встречавшиеся чаты. */
const RECENT_RUNS = 5;

/** Чаты из последних запусков этой автоматизации — их можно выбрать, а не вводить. */
function useRecentChats(automationId: string | undefined, enabled: boolean): KnownChat[] {
  const list = useExecutions(
    { automation_id: automationId, limit: RECENT_RUNS },
    { enabled: enabled && !!automationId },
  );
  const ids = enabled && automationId ? (list.data?.items ?? []).map((e) => e.id) : [];
  const details = useExecutionDetails(ids);
  const payloads = details.map((d) => d.data?.trigger_payload);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  return useMemo(() => uniqueChats(payloads), [JSON.stringify(payloads)]);
}

/**
 * «Откуда слушаем сообщения» вместо сырого массива chat_ids: из всех чатов бота или только из
 * выбранных, или из всех, кроме выбранных (если у блока есть парное exclude_<поле>). Пустой список — все чаты,
 * как и раньше; хранение — те же массивы ID (chat_ids или exclude_chat_ids, второй при этом пуст).
 */
export function ChatListField(props: FieldProps) {
  const ctx = props.registry.formContext as SettingsFormContext;
  const excludeField = props.uiSchema?.["ui:options"]?.excludeField as string | undefined;
  const asIds = (v: unknown): number[] => (Array.isArray(v) ? v : []);
  const included = asIds(props.formData);
  const excluded = excludeField ? asIds(ctx.formData[excludeField]) : [];
  const [mode, setMode] = useState<Mode>(included.length ? "only" : excluded.length ? "except" : "all");
  const ids = mode === "except" ? excluded : included;
  // Оба списка — одним изменением, иначе второе затрёт первое.
  const save = (m: Mode, list: number[]) => {
    if (!excludeField || !ctx.patchSettings) return props.onChange(m === "except" ? [] : list);
    ctx.patchSettings({
      [props.name]: m === "only" ? list : [],
      [excludeField]: m === "except" ? list : [],
    });
  };
  const [input, setInput] = useState("");
  const [error, setError] = useState<string | null>(null);
  const disabled = props.disabled || props.readonly;
  const recent = useRecentChats(ctx.automationId, mode !== "all" && !disabled);
  const titleOf = (id: number) => recent.find((c) => c.id === id)?.title;
  const offered = recent.filter((c) => !ids.includes(c.id));

  const add = (raw: string) => {
    const r = parseChatId(raw, ids);
    if ("error" in r) return setError(r.error);
    setError(null);
    setInput("");
    save(mode, [...ids, r.id]);
  };

  return (
    <Stack gap={6} mb={12}>
      <Select
        label="Откуда слушаем сообщения"
        data={[
          { value: "all", label: "Из всех чатов, где есть бот" },
          { value: "only", label: "Только из выбранных чатов" },
          ...(excludeField ? [{ value: "except", label: "Из всех, кроме выбранных" }] : []),
        ]}
        value={mode}
        allowDeselect={false}
        disabled={disabled}
        comboboxProps={{ withinPortal: true }}
        onChange={(v) => {
          const next = (v ?? "all") as Mode;
          setMode(next);
          setError(null);
          // Список переезжает между «только» и «кроме»; «из всех» очищает.
          save(next, next === "all" ? [] : ids);
        }}
      />
      {mode !== "all" && (
        <>
          {ids.length > 0 ? (
            <Stack gap={4}>
              {ids.map((id) => (
                <Group key={id} className="af-chat-item" justify="space-between" wrap="nowrap" gap="xs">
                  <Text size="sm" truncate>
                    {titleOf(id) ? `${titleOf(id)} · ` : ""}
                    <Text span ff="monospace" size="sm" c={titleOf(id) ? "dimmed" : undefined}>
                      {id}
                    </Text>
                  </Text>
                  {!disabled && (
                    <CloseButton
                      size="sm"
                      aria-label={`Убрать чат ${id}`}
                      onClick={() => save(mode, ids.filter((x) => x !== id))}
                    />
                  )}
                </Group>
              ))}
            </Stack>
          ) : (
            <Alert color="yellow" p="xs">
              <Text size="xs">
                {mode === "except"
                  ? "Добавьте чаты, которые нужно пропускать: пока список пуст, бот слушает все чаты."
                  : "Добавьте хотя бы один чат: пока список пуст, бот слушает все чаты."}
              </Text>
            </Alert>
          )}
          {!disabled && (
            <Group gap="xs" align="flex-start" wrap="nowrap">
              <TextInput
                style={{ flex: 1 }}
                aria-label="ID чата"
                placeholder="Например -1001234567890"
                value={input}
                error={error}
                onChange={(e) => {
                  setInput(e.currentTarget.value);
                  setError(null);
                }}
                onKeyDown={(e) => {
                  if (e.key === "Enter") {
                    e.preventDefault();
                    add(input);
                  }
                }}
              />
              <Button variant="default" onClick={() => add(input)}>
                Добавить
              </Button>
            </Group>
          )}
          {!disabled && offered.length > 0 && (
            <Stack gap={4}>
              <Text size="xs" c="dimmed">
                Встречались в запусках этой автоматизации:
              </Text>
              <Group gap={6}>
                {offered.map((c) => (
                  <Button key={c.id} size="compact-xs" variant="light" onClick={() => add(String(c.id))}>
                    + {c.title} ({c.id})
                  </Button>
                ))}
              </Group>
            </Stack>
          )}
          <Text size="xs" c="dimmed">
            Где взять ID: включите автоматизацию и напишите в нужный чат — чат появится в подсказках выше и в
            истории запусков («Запуски» → запуск → «Данные триггера» → chat → id). У групп и каналов ID
            начинается с -100.
          </Text>
        </>
      )}
    </Stack>
  );
}
