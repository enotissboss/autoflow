import { Alert, Anchor, Badge, Box, Code, Group, Paper, ScrollArea, Stack, Text, Title } from "@mantine/core";
import { useMemo } from "react";
import { Link, useParams } from "react-router-dom";
import { isApiError } from "../api/errors";
import { useAutomation, useAutomationVersion } from "../api/queries/automations";
import { useBlocks } from "../api/queries/blocks";
import { isRunning, useExecution } from "../api/queries/executions";
import { ErrorState } from "../components/ErrorState";
import { Loader } from "../components/Loader";
import { StatusBadge } from "../components/StatusBadge";
import { ExecutionGraph } from "../features/execution-view/ExecutionGraph";
import { runStatusFromSteps } from "../features/execution-view/runStatus";
import { RunErrorText, StepsList } from "../features/execution-view/StepsList";
import { formatDateTime, formatDuration } from "../lib/format";

export function ExecutionPage() {
  const { id } = useParams<{ id: string }>();
  const execution = useExecution(id);
  const blocks = useBlocks();
  const e = execution.data;
  // Схема той версии, что выполнялась; у тестового запуска черновика (version = null) — текущий черновик.
  const version = useAutomationVersion(e?.automation_id, e?.version);
  const draft = useAutomation(e && e.version === null ? e.automation_id : undefined);
  const graph = e?.version === null ? draft.data?.draft.graph : version.data?.graph;
  const graphQuery = e?.version === null ? draft : version;
  const runStatus = useMemo(() => runStatusFromSteps(e?.steps ?? []), [e]);

  if (execution.isPending) return <Loader />;
  if (execution.isError)
    return (
      <Box p="md">
        <ErrorState
          error={execution.error}
          title={
            isApiError(execution.error) && execution.error.status === 404
              ? "Запуск не найден"
              : "Не удалось загрузить запуск"
          }
          onRetry={() => execution.refetch()}
        />
      </Box>
    );

  const data = execution.data;

  return (
    <Stack gap={0} className="af-split-page">
      <Paper withBorder radius={0} px="md" py="xs">
        <Group gap="sm" wrap="wrap">
          <Anchor component={Link} to="/executions" size="sm">
            ←
          </Anchor>
          <Title order={4}>
            <Anchor component={Link} to={`/automations/${data.automation_id}`} inherit>
              {data.automation_name}
            </Anchor>
          </Title>
          <Text size="sm" c="dimmed">
            {data.version ? `версия ${data.version}` : "черновик"}
          </Text>
          {data.is_test && <Badge variant="outline">тест</Badge>}
          <StatusBadge status={data.status} />
          <Text size="sm" c="dimmed">
            {formatDateTime(data.started_at)} ·{" "}
            {isRunning(data.status) ? "выполняется…" : formatDuration(data.duration_ms)}
          </Text>
        </Group>
      </Paper>
      {data.error && (
        <Alert color="red" radius={0} py="xs">
          <RunErrorText text={data.error} graph={graph} blocks={blocks.data ?? []} />
        </Alert>
      )}
      <div className="af-split">
        <Box className="af-split__main">
          {graphQuery.isPending || blocks.isPending ? (
            <Loader />
          ) : graphQuery.isError || blocks.isError || !graph ? (
            <Box p="md">
              <ErrorState
                error={graphQuery.error ?? blocks.error}
                title="Не удалось загрузить схему"
                onRetry={() => graphQuery.refetch()}
              />
            </Box>
          ) : (
            <ExecutionGraph graph={graph} blocks={blocks.data} runStatus={runStatus} />
          )}
        </Box>
        <ScrollArea
          className="af-split__side"
          style={{
            borderLeft: "1px solid var(--mantine-color-default-border)",
            background: "var(--mantine-color-body)",
            flexShrink: 0,
          }}
        >
          <Stack p="md" gap="sm">
            <Group gap="xs">
              <span className="aa-legend aa-legend--success" /> <Text size="xs">успех</Text>
              <span className="aa-legend aa-legend--failed" /> <Text size="xs">ошибка</Text>
              <span className="aa-legend aa-legend--not_reached" /> <Text size="xs">не дошли</Text>
            </Group>
            <Title order={5}>Шаги</Title>
            <StepsList steps={data.steps} blocks={blocks.data ?? []} graph={graph} />
            <Title order={5}>Данные триггера</Title>
            <Code block fz="xs">
              {JSON.stringify(data.trigger_payload, null, 2)}
            </Code>
          </Stack>
        </ScrollArea>
      </div>
    </Stack>
  );
}
