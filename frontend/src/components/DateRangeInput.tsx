import {
  ActionIcon,
  Button,
  CloseButton,
  Group,
  Input,
  Modal,
  Popover,
  SimpleGrid,
  Stack,
  Text,
  UnstyledButton,
} from "@mantine/core";
import { useMediaQuery } from "@mantine/hooks";
import dayjs from "dayjs";
import { useState } from "react";
import { formatRu, monthGrid, MONTHS, pickDay, presets, WEEKDAYS, ymd, type Range } from "./dateRange";
import { Icon } from "./Icon";

type Props = {
  label?: string;
  value: Range;
  onChange: (range: Range) => void;
  w?: number;
};

/**
 * Выбор периода в цветах темы (вместо системного календаря браузера).
 * Неделя с понедельника; «по» не бывает раньше «с». На телефоне — во весь экран.
 */
export function DateRangeInput({ label = "Период", value, onChange, w = 250 }: Props) {
  const isMobile = !!useMediaQuery("(max-width: 48em)");
  const [opened, setOpened] = useState(false);
  const [draft, setDraft] = useState<Range>(value);
  const [month, setMonth] = useState(() => dayjs(value.from || undefined).startOf("month"));

  const open = () => {
    setDraft(value);
    setMonth(dayjs(value.from || undefined).startOf("month"));
    setOpened(true);
  };
  const apply = (r: Range) => {
    onChange(r.from && !r.to ? { from: r.from, to: r.from } : r);
    setOpened(false);
  };

  const text = value.from
    ? value.from === value.to || !value.to
      ? formatRu(value.from)
      : `${formatRu(value.from)} — ${formatRu(value.to)}`
    : "";

  const today = ymd(dayjs());
  const days = monthGrid(month.year(), month.month());
  const inRange = (d: string) => draft.from && draft.to && d >= draft.from && d <= draft.to;

  const picker = (
    <Stack gap="sm" className="af-daterange">
      <Group gap={6} wrap="wrap">
        {presets().map((p) => (
          <Button key={p.label} size="compact-xs" variant="light" onClick={() => apply(p.range)}>
            {p.label}
          </Button>
        ))}
      </Group>
      <Group justify="space-between">
        <ActionIcon
          variant="subtle"
          onClick={() => setMonth(month.subtract(1, "month"))}
          aria-label="Предыдущий месяц"
        >
          ‹
        </ActionIcon>
        <Text fw={600} size="sm">
          {MONTHS[month.month()]} {month.year()}
        </Text>
        <ActionIcon
          variant="subtle"
          onClick={() => setMonth(month.add(1, "month"))}
          aria-label="Следующий месяц"
        >
          ›
        </ActionIcon>
      </Group>
      <SimpleGrid cols={7} spacing={2} verticalSpacing={2}>
        {WEEKDAYS.map((d) => (
          <Text key={d} size="xs" c="dimmed" ta="center">
            {d}
          </Text>
        ))}
        {days.map((d) => (
          <UnstyledButton
            key={d}
            className="af-daterange__day"
            data-outside={dayjs(d).month() !== month.month() || undefined}
            data-today={d === today || undefined}
            data-edge={d === draft.from || d === draft.to || undefined}
            data-in-range={inRange(d) || undefined}
            onClick={() => setDraft(pickDay(draft, d))}
            aria-label={formatRu(d)}
          >
            {dayjs(d).date()}
          </UnstyledButton>
        ))}
      </SimpleGrid>
      <Text size="xs" c="dimmed">
        {draft.from
          ? draft.to
            ? `${formatRu(draft.from)} — ${formatRu(draft.to)}`
            : `С ${formatRu(draft.from)} — выберите конец периода`
          : "Выберите начало периода"}
      </Text>
      <Group justify="space-between">
        <Button variant="subtle" size="xs" onClick={() => apply({ from: "", to: "" })}>
          Сбросить
        </Button>
        <Button size="xs" onClick={() => apply(draft)} disabled={!draft.from}>
          Применить
        </Button>
      </Group>
    </Stack>
  );

  const field = (
    <Input
      component="button"
      type="button"
      pointer
      onClick={open}
      w={isMobile ? "100%" : w}
      rightSection={
        value.from ? (
          <CloseButton
            size="sm"
            aria-label="Сбросить период"
            onClick={(e) => {
              e.stopPropagation();
              onChange({ from: "", to: "" });
            }}
          />
        ) : (
          <Icon name="calendar" size={16} className="af-muted" />
        )
      }
      rightSectionPointerEvents="all"
    >
      {text || <Input.Placeholder>Любой период</Input.Placeholder>}
    </Input>
  );

  return (
    <Input.Wrapper label={label} w={isMobile ? "100%" : w}>
      {isMobile ? (
        <>
          {field}
          <Modal opened={opened} onClose={() => setOpened(false)} title={label} fullScreen>
            {picker}
          </Modal>
        </>
      ) : (
        <Popover opened={opened} onChange={setOpened} position="bottom-start" shadow="md" width={300}>
          <Popover.Target>{field}</Popover.Target>
          <Popover.Dropdown>{picker}</Popover.Dropdown>
        </Popover>
      )}
    </Input.Wrapper>
  );
}
