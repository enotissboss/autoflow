import { Chip, Group, Stack, Text } from "@mantine/core";
import type { FieldProps } from "@rjsf/utils";

const DAYS = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"];

/** Дни недели (1 — понедельник) кнопками Пн…Вс вместо списка чисел. Хранение — тот же массив. */
export function WeekdaysField(props: FieldProps) {
  const days: number[] = Array.isArray(props.formData) ? props.formData : [];
  const disabled = props.disabled || props.readonly;
  const title = (props.schema as { title?: string }).title ?? "Дни недели";
  return (
    <Stack gap={4} mb={12}>
      <Text size="sm" fw={500}>
        {title.replace(/\s*\(.*\)$/, "")}
      </Text>
      <Chip.Group
        multiple
        value={days.map(String)}
        onChange={(v) => props.onChange(v.map(Number).sort((a, b) => a - b))}
      >
        <Group gap={4}>
          {DAYS.map((d, i) => (
            <Chip key={d} value={String(i + 1)} size="xs" disabled={disabled}>
              {d}
            </Chip>
          ))}
        </Group>
      </Chip.Group>
    </Stack>
  );
}
