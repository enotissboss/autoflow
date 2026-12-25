import { ActionIcon, Button, Group, Loader, Text, Tooltip } from "@mantine/core";
import { Icon } from "../../components/Icon";
import type { SaveState } from "./useAutosave";

type Props = { state: SaveState; onRetry: () => void };

const COMPACT_LABEL: Record<SaveState, string> = {
  saved: "Сохранено",
  saving: "Сохраняется…",
  dirty: "Есть изменения — сохранятся сами",
  error: "Ошибка сохранения — нажмите, чтобы повторить",
  conflict: "Схема изменена в другой вкладке",
};

/** Компактная шапка редактора (ТЗ «удобство», п. 3): значок вместо текста, слова — в подсказке. */
export function SaveIcon({ state, onRetry, hint }: Props & { hint?: string }) {
  const color = state === "error" ? "red" : state === "conflict" ? "orange" : "gray";
  return (
    <Tooltip label={hint ? `${COMPACT_LABEL[state]} · ${hint}` : COMPACT_LABEL[state]} withArrow>
      <ActionIcon
        variant="subtle"
        color={color}
        size="md"
        aria-label={COMPACT_LABEL[state]}
        onClick={onRetry}
      >
        {state === "saving" ? (
          <Loader size={14} />
        ) : state === "error" || state === "conflict" ? (
          <Icon name="alert" size={16} />
        ) : state === "dirty" ? (
          <span style={{ width: 7, height: 7, borderRadius: 999, background: "currentColor" }} />
        ) : (
          <Icon name="check" size={16} />
        )}
      </ActionIcon>
    </Tooltip>
  );
}

/** Состояние автосохранения; при смене состояния текст плавно появляется (af-swap). */
export function SaveIndicator(props: Props) {
  return (
    <div key={props.state} className="af-swap">
      <Content {...props} />
    </div>
  );
}

function Content({ state, onRetry }: Props) {
  if (state === "saving")
    return (
      <Group gap={6}>
        <Loader size={12} />
        <Text size="sm" c="dimmed">
          Сохраняется…
        </Text>
      </Group>
    );
  if (state === "dirty")
    return (
      <Text size="sm" c="dimmed">
        Есть изменения…
      </Text>
    );
  if (state === "error")
    return (
      <Group gap={6}>
        <Text size="sm" c="red">
          Ошибка сохранения
        </Text>
        <Button size="compact-xs" variant="subtle" color="red" onClick={onRetry}>
          Повторить
        </Button>
      </Group>
    );
  if (state === "conflict")
    return (
      <Text size="sm" c="orange">
        Схема изменена в другой вкладке
      </Text>
    );
  return (
    <Text size="sm" c="dimmed">
      ✓ Сохранено
    </Text>
  );
}
