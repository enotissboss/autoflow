import { Select, Stack, Text } from "@mantine/core";
import { useEffect, useState, type ComponentProps } from "react";
import { ChipInput } from "../data-chips/ChipInput";
import type { DataKind } from "../flow-editor/templates";
import { choiceLabel, CUSTOM_LABEL, NONE_LABEL } from "./choiceLabels";

const CUSTOM = "__custom";
const NONE = "__none";

type Props = Omit<ComponentProps<typeof ChipInput>, "kind"> & {
  kind: Exclude<DataKind, null>;
  required?: boolean;
  /** Подсказка поля (формат ID): видна, только когда вводят вручную. */
  hint?: string;
  /** Обязательное пустое поле сразу получает первый вариант (чат — из триггера). */
  preselect?: boolean;
};

/**
 * Выбор вместо технического поля: «В тот же чат, откуда пришло сообщение» / «В другой чат — ввести ID».
 * Варианты — данные нужного типа из прошлых блоков; хранится тот же шаблон {{ … }}.
 */
export function DataChoice({ kind, required, hint, preselect, ...input }: Props) {
  const options = input.options.filter((o) => o.kind === kind);
  const known = options.some((o) => o.value === input.value);
  const [custom, setCustom] = useState(() => input.value !== "" && !known);

  useEffect(() => {
    if (preselect && required && input.value === "" && !custom && options.length > 0)
      input.onChange(options[0].value);
    // Только когда появились варианты (блок подключили) или поле очистили.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [options.length, input.value === ""]);

  if (options.length === 0)
    return (
      <Stack gap={4}>
        <ChipInput {...input} kind={kind} />
        <Text size="xs" c="dimmed">
          {hint ? `${hint}. ` : ""}Соедините блок с предыдущими, чтобы выбрать их данные из списка.
        </Text>
      </Stack>
    );

  const value = custom ? CUSTOM : known ? input.value : input.value === "" && !required ? NONE : null;
  return (
    <Stack gap={4}>
      <Select
        id={input.id}
        aria-label={input.ariaLabel}
        data={[
          ...options.map((o) => ({ value: o.value, label: choiceLabel(kind, o, options) })),
          ...(required ? [] : [{ value: NONE, label: NONE_LABEL[kind] }]),
          { value: CUSTOM, label: CUSTOM_LABEL[kind] },
        ]}
        value={value}
        placeholder="Выберите…"
        allowDeselect={false}
        disabled={input.disabled}
        error={input.invalid ? true : undefined}
        comboboxProps={{ withinPortal: true }}
        onChange={(v) => {
          if (v === CUSTOM) {
            setCustom(true);
            if (known) input.onChange("");
            return;
          }
          setCustom(false);
          input.onChange(v === NONE || !v ? "" : v);
        }}
      />
      {custom && (
        <>
          <ChipInput {...input} id={`${input.id}__custom`} kind={kind} />
          {hint && (
            <Text size="xs" c="dimmed">
              {hint}
            </Text>
          )}
        </>
      )}
    </Stack>
  );
}
