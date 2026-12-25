import { Anchor, Badge, Group, Pagination, Select, Stack, Table, Text } from "@mantine/core";
import { useMediaQuery } from "@mantine/hooks";
import { DateRangeInput } from "../components/DateRangeInput";
import { normalizeRange } from "../components/dateRange";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { useAutomations } from "../api/queries/automations";
import { useExecutions } from "../api/queries/executions";
import type { ExecutionStatus } from "../api/types";
import { EmptyState } from "../components/EmptyState";
import { PageHeader } from "../components/PageHeader";
import { QueryState } from "../components/QueryState";
import { StatusBadge } from "../components/StatusBadge";
import { formatDateTime, formatDuration, pageToOffset, totalPages } from "../lib/format";

const LIMIT = 20;
const STATUSES: { value: ExecutionStatus; label: string }[] = [
  { value: "queued", label: "В очереди" },
  { value: "running", label: "Выполняется" },
  { value: "waiting", label: "Ждёт события" },
  { value: "success", label: "Успешно" },
  { value: "failed", label: "Ошибка" },
];

/** Начало дня (from) / конец дня (to) в ISO по локальному времени. */
const dayStart = (d: string) => (d ? new Date(`${d}T00:00:00`).toISOString() : undefined);
const dayEnd = (d: string) => (d ? new Date(`${d}T23:59:59.999`).toISOString() : undefined);

export function ExecutionsPage() {
  const isMobile = !!useMediaQuery("(max-width: 48em)");
  const navigate = useNavigate();
  // Фильтры в адресной строке: ссылкой «История запусков» можно открыть уже отфильтрованный список.
  const [sp, setSp] = useSearchParams();
  const automationId = sp.get("automation_id");
  const status = sp.get("status") as ExecutionStatus | null;
  // «По» раньше «С» (руками в адресе) — меняем местами.
  const { from, to } = normalizeRange({ from: sp.get("from") ?? "", to: sp.get("to") ?? "" });
  const page = Number(sp.get("page") ?? 1) || 1;

  const set = (patch: Record<string, string | null>) => {
    const next = new URLSearchParams(sp);
    for (const [k, v] of Object.entries(patch)) {
      if (v) next.set(k, v);
      else next.delete(k);
    }
    if (!("page" in patch)) next.delete("page");
    setSp(next, { replace: true });
  };

  const automations = useAutomations({ limit: 100 });
  const list = useExecutions({
    automation_id: automationId ?? undefined,
    status: status ?? undefined,
    from: dayStart(from),
    to: dayEnd(to),
    limit: LIMIT,
    offset: pageToOffset(page, LIMIT),
  });
  const filtered = !!(automationId || status || from || to);

  return (
    <>
      <PageHeader title="История запусков" />
      <Group mb="md" align="flex-end" wrap="wrap">
        <Select
          label="Автоматизация"
          placeholder="Все"
          clearable
          searchable
          data={(automations.data?.items ?? []).map((a) => ({ value: a.id, label: a.name }))}
          value={automationId}
          onChange={(v) => set({ automation_id: v })}
          w={260}
          nothingFoundMessage="Не найдено"
        />
        <Select
          label="Статус"
          placeholder="Любой"
          clearable
          data={STATUSES}
          value={status}
          onChange={(v) => set({ status: v })}
          w={170}
        />
        <DateRangeInput value={{ from, to }} onChange={(r) => set({ from: r.from, to: r.to })} />
      </Group>
      <QueryState
        query={list}
        isEmpty={(d) => d.items.length === 0}
        empty={
          <EmptyState
            title={filtered ? "По этим фильтрам запусков нет" : "Запусков пока нет"}
            description={
              filtered
                ? undefined
                : "Они появятся, когда включённая автоматизация сработает или вы сделаете тестовый запуск."
            }
          />
        }
      >
        {(d) => (
          <Stack>
            <Table.ScrollContainer minWidth={isMobile ? 0 : 760}>
              <Table highlightOnHover className="af-cards">
                <Table.Thead>
                  <Table.Tr>
                    <Table.Th>Начало</Table.Th>
                    <Table.Th>Автоматизация</Table.Th>
                    <Table.Th>Версия</Table.Th>
                    <Table.Th>Статус</Table.Th>
                    <Table.Th>Длительность</Table.Th>
                    <Table.Th>Ошибка</Table.Th>
                  </Table.Tr>
                </Table.Thead>
                <Table.Tbody>
                  {d.items.map((e) => (
                    <Table.Tr
                      key={e.id}
                      style={{ cursor: "pointer" }}
                      onClick={() => navigate(`/executions/${e.id}`)}
                    >
                      <Table.Td data-label="Начало">
                        <Anchor
                          component={Link}
                          to={`/executions/${e.id}`}
                          size="sm"
                          onClick={(ev) => ev.stopPropagation()}
                        >
                          {formatDateTime(e.started_at)}
                        </Anchor>
                      </Table.Td>
                      <Table.Td data-primary>{e.automation_name}</Table.Td>
                      <Table.Td data-label="Версия">
                        <Group gap={4} wrap="nowrap">
                          <Text size="sm">{e.version ? `v${e.version}` : "черновик"}</Text>
                          {e.is_test && (
                            <Badge size="xs" variant="outline">
                              тест
                            </Badge>
                          )}
                          {e.started_by_name && (
                            <Text size="xs" c="dimmed">
                              {e.started_by_name}
                            </Text>
                          )}
                        </Group>
                      </Table.Td>
                      <Table.Td data-label="Статус">
                        <StatusBadge status={e.status} />
                      </Table.Td>
                      <Table.Td data-label="Длительность">{formatDuration(e.duration_ms)}</Table.Td>
                      <Table.Td data-label="Ошибка">
                        <Text size="sm" c="red" lineClamp={2} maw={320}>
                          {e.error ?? ""}
                        </Text>
                      </Table.Td>
                    </Table.Tr>
                  ))}
                </Table.Tbody>
              </Table>
            </Table.ScrollContainer>
            {d.total > LIMIT && (
              <Pagination
                total={totalPages(d.total, LIMIT)}
                value={page}
                onChange={(p) => set({ page: String(p) })}
              />
            )}
          </Stack>
        )}
      </QueryState>
    </>
  );
}
