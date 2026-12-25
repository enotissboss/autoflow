import { Accordion, Code, Group, Stack, Text } from "@mantine/core";
import { useMemo, type CSSProperties } from "react";
import type { BlockDefinition, ExecutionStep, Graph } from "../../api/types";
import { buildCatalog } from "../flow-editor/blockCatalog";
import { graphToFlow } from "../flow-editor/graphConvert";
import { humanizeNodeIds } from "../flow-editor/nodeNames";
import { nodeLabel } from "../flow-editor/selection";
import { StatusBadge } from "../../components/StatusBadge";
import { formatDuration } from "../../lib/format";

function Json({ value }: { value: unknown }) {
  if (value === null || value === undefined)
    return (
      <Text size="xs" c="dimmed">
        —
      </Text>
    );
  return (
    <Code block fz="xs" style={{ maxHeight: 220, overflow: "auto" }}>
      {JSON.stringify(value, null, 2)}
    </Code>
  );
}

/** Шаги запуска: вход, выход, ошибка, попытки, длительность. */
export function StepsList({
  steps,
  blocks,
  graph,
}: {
  steps: ExecutionStep[];
  blocks: BlockDefinition[];
  /** Схема запуска: шаги и ошибки называют блоки по-человечески, а не n5. */
  graph?: Graph | null;
}) {
  const named = useMemo(() => {
    if (!graph) return null;
    return { nodes: graphToFlow(graph).nodes, catalog: buildCatalog(blocks) };
  }, [graph, blocks]);
  if (steps.length === 0)
    return (
      <Text size="sm" c="dimmed">
        Шагов пока нет.
      </Text>
    );
  const title = (s: ExecutionStep) =>
    named && named.nodes.some((n) => n.id === s.node_id)
      ? nodeLabel(s.node_id, named.nodes, named.catalog)
      : (blocks.find((b) => b.type === s.block_type)?.title ?? s.block_type);
  const errorText = (text: string) => (named ? humanizeNodeIds(text, named.nodes, named.catalog) : text);
  return (
    <Accordion
      variant="separated"
      multiple
      defaultValue={steps.filter((s) => s.status === "failed").map((s) => s.node_id)}
    >
      {steps.map((s, i) => (
        <Accordion.Item
          key={`${s.node_id}-${s.started_at}`}
          value={s.node_id}
          className="af-stagger"
          style={{ "--af-i": Math.min(i, 10) } as CSSProperties}
        >
          <Accordion.Control>
            <Group justify="space-between" wrap="nowrap" pr="xs">
              <Stack gap={0}>
                <Text size="sm" fw={500}>
                  {title(s)}
                </Text>
                <Text size="xs" c="dimmed">
                  {formatDuration(s.duration_ms)}
                  {s.attempts > 1 ? ` · попыток: ${s.attempts}` : ""}
                  {s.port ? ` · выход: ${s.port}` : ""}
                </Text>
              </Stack>
              <StatusBadge status={s.status} />
            </Group>
          </Accordion.Control>
          <Accordion.Panel>
            <Stack gap="xs">
              {s.error && (
                <Text size="sm" c="red">
                  {errorText(s.error)}
                </Text>
              )}
              <Text size="xs" fw={600}>
                Вход
              </Text>
              <Json value={s.input} />
              <Text size="xs" fw={600}>
                Выход
              </Text>
              <Json value={s.output} />
            </Stack>
          </Accordion.Panel>
        </Accordion.Item>
      ))}
    </Accordion>
  );
}

/** Ошибка запуска с названиями блоков вместо n5 (если известна схема). */
export function RunErrorText({
  text,
  graph,
  blocks,
}: {
  text: string;
  graph?: Graph | null;
  blocks: BlockDefinition[];
}) {
  const human = useMemo(
    () => (graph ? humanizeNodeIds(text, graphToFlow(graph).nodes, buildCatalog(blocks)) : text),
    [text, graph, blocks],
  );
  return <>{human}</>;
}
