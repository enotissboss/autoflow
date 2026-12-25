import { Anchor, Group, Paper, SimpleGrid, Stack, Text, Tooltip } from "@mantine/core";
import { Link } from "react-router-dom";
import { useDashboard } from "../../api/queries/automations";
import type { Dashboard } from "../../api/types";
import { Icon } from "../../components/Icon";

const WEEKDAY = new Intl.DateTimeFormat("ru-RU", { weekday: "short", timeZone: "UTC" });
const DATE = new Intl.DateTimeFormat("ru-RU", { day: "numeric", month: "long", timeZone: "UTC" });
const money = (v: number) => (v === 0 ? "$0" : v < 0.01 ? "< $0,01" : `$${v.toFixed(2).replace(".", ",")}`);

const REASON_ICON = { trigger_error: "alert", failed_runs: "stop", unpublished: "clock" } as const;

/**
 * Дашборд на главной (ТЗ «удобство», этап 6): запуски за неделю, включённые, расходы ИИ и
 * «Требуют внимания». Пустое пространство дашборд не показывает — там онбординг.
 */
export function DashboardPanel() {
  const q = useDashboard();
  const d = q.data;
  if (!d || d.automations_total === 0) return null;
  return (
    <Stack gap="sm" mb="md">
      <SimpleGrid cols={{ base: 1, xs: 3 }} spacing="sm">
        <Paper withBorder p="sm" radius="md">
          <Group justify="space-between" align="flex-start" wrap="nowrap">
            <Stack gap={0}>
              <Text size="xs" c="dimmed">
                Запуски за 7 дней
              </Text>
              <Text fw={700} size="xl">
                {d.runs_total}
              </Text>
              <Text size="xs" c={d.runs_failed ? "red" : "dimmed"}>
                {d.runs_failed ? `с ошибкой: ${d.runs_failed}` : "без ошибок"}
              </Text>
            </Stack>
            <RunsChart days={d.days} />
          </Group>
        </Paper>
        <Paper withBorder p="sm" radius="md">
          <Text size="xs" c="dimmed">
            Включено
          </Text>
          <Text fw={700} size="xl">
            {d.automations_active}{" "}
            <Text span size="sm" c="dimmed" fw={400}>
              из {d.automations_total}
            </Text>
          </Text>
          <Text size="xs" c="dimmed">
            автоматизаций работают
          </Text>
        </Paper>
        <Paper withBorder p="sm" radius="md">
          <Text size="xs" c="dimmed">
            ИИ за 7 дней
          </Text>
          <Text fw={700} size="xl">
            {money(d.ai_cost)}
          </Text>
          <Text size="xs" c="dimmed">
            запросов: {d.ai_requests}
          </Text>
        </Paper>
      </SimpleGrid>
      {d.attention.length > 0 && (
        <Paper withBorder p="sm" radius="md">
          <Text size="sm" fw={600} mb={6}>
            Требуют внимания
          </Text>
          <Stack gap={6}>
            {d.attention.map((a) => (
              <Group key={a.automation_id} gap={8} wrap="nowrap">
                <Text c={a.reason === "unpublished" ? "yellow" : "red"} lh={0}>
                  <Icon name={REASON_ICON[a.reason]} size={16} />
                </Text>
                <Anchor component={Link} to={`/automations/${a.automation_id}`} size="sm" fw={500} truncate>
                  {a.name}
                </Anchor>
                <Text size="sm" c="dimmed" truncate>
                  {a.detail}
                </Text>
              </Group>
            ))}
          </Stack>
        </Paper>
      )}
    </Stack>
  );
}

/** Мини-график: по дню два столбца — успешно и с ошибкой; подсказка с цифрами на каждом дне. */
function RunsChart({ days }: { days: Dashboard["days"] }) {
  const max = Math.max(1, ...days.map((d) => Math.max(d.success, d.failed)));
  const H = 44;
  const bar = (v: number) => (v === 0 ? 0 : Math.max(3, Math.round((v / max) * H)));
  return (
    <Stack gap={4} align="flex-end">
      <svg width={days.length * 14} height={H} role="img" aria-label="Запуски по дням">
        {days.map((d, i) => {
          const day = new Date(`${d.day}T00:00:00Z`);
          return (
            <Tooltip
              key={d.day}
              label={`${DATE.format(day)}: успешно ${d.success}, с ошибкой ${d.failed}`}
              withArrow
            >
              <g>
                <rect x={i * 14} y={0} width={12} height={H} fill="transparent" />
                <rect
                  x={i * 14}
                  y={H - bar(d.success)}
                  width={5}
                  height={bar(d.success)}
                  rx={2}
                  fill="var(--mantine-color-teal-6)"
                />
                <rect
                  x={i * 14 + 6}
                  y={H - bar(d.failed)}
                  width={5}
                  height={bar(d.failed)}
                  rx={2}
                  fill="var(--mantine-color-red-6)"
                />
                <title>{WEEKDAY.format(day)}</title>
              </g>
            </Tooltip>
          );
        })}
      </svg>
      <Group gap={8}>
        <Group gap={3}>
          <span className="af-legend-dot" style={{ background: "var(--mantine-color-teal-6)" }} />
          <Text size="10px" c="dimmed">
            успешно
          </Text>
        </Group>
        <Group gap={3}>
          <span className="af-legend-dot" style={{ background: "var(--mantine-color-red-6)" }} />
          <Text size="10px" c="dimmed">
            ошибка
          </Text>
        </Group>
      </Group>
    </Stack>
  );
}
