import {
  Alert,
  Badge,
  Button,
  Drawer,
  Group,
  ScrollArea,
  Skeleton,
  Stack,
  Text,
  UnstyledButton,
} from "@mantine/core";
import { useMediaQuery } from "@mantine/hooks";
import { useMemo, useState } from "react";
import { useAutomationVersions } from "../../api/queries/automations";
import type { AutomationVersionDetail, BlockDefinition, Graph } from "../../api/types";
import { confirmAction } from "../../components/ConfirmDialog";
import { formatDateTime } from "../../lib/format";
import { diffGraphs } from "../flow-editor/graphDiff";
import { GraphPreview } from "../flow-editor/GraphPreview";

type Props = {
  opened: boolean;
  onClose: () => void;
  automationId: string;
  latestVersion: number | null;
  activeVersion: number | null;
  currentGraph: Graph;
  blocks: BlockDefinition[];
  /** Заменить схему в редакторе выбранной версией (отменяется Ctrl+Z). */
  onRestore: (version: AutomationVersionDetail) => void;
};

/** История опубликованных версий: кто и когда, чем отличается от текущей схемы, откат. */
export function VersionsDrawer(props: Props) {
  const { opened, onClose, automationId, latestVersion, activeVersion, currentGraph, blocks, onRestore } =
    props;
  const isMobile = useMediaQuery("(max-width: 48em)");
  const versions = useAutomationVersions(automationId, opened ? latestVersion : null);
  const [selected, setSelected] = useState<number | null>(null);
  const picked = versions.find((q) => q.data?.version === selected)?.data;

  const restore = async (v: AutomationVersionDetail) => {
    const ok = await confirmAction({
      title: `Вернуть версию ${v.version}?`,
      message:
        "Схема в редакторе заменится этой версией. Это черновик: чтобы она заработала, опубликуйте его. Отменить можно Ctrl+Z.",
      confirmLabel: "Вернуть",
      danger: false,
    });
    if (!ok) return;
    onRestore(v);
    onClose();
  };

  return (
    <Drawer
      opened={opened}
      onClose={onClose}
      title="Версии"
      position={isMobile ? "bottom" : "right"}
      size={isMobile ? "92%" : picked ? 760 : 380}
      padding="md"
    >
      {!latestVersion ? (
        <Text size="sm" c="dimmed">
          Опубликованных версий пока нет. Каждая публикация создаёт версию — к ней можно будет вернуться.
        </Text>
      ) : (
        <Group align="stretch" gap="md" wrap={isMobile ? "wrap" : "nowrap"}>
          <ScrollArea.Autosize mah={isMobile ? 260 : "calc(100vh - 110px)"} w={isMobile ? "100%" : 320}>
            <Stack gap={6}>
              {versions.map((q, i) => {
                const n = latestVersion - i;
                if (!q.data)
                  return q.isError ? (
                    <Text key={n} size="xs" c="dimmed">
                      Версия {n} не загрузилась
                    </Text>
                  ) : (
                    <Skeleton key={n} h={52} />
                  );
                const v = q.data;
                return (
                  <UnstyledButton
                    key={v.version}
                    className="af-version-item"
                    data-selected={v.version === selected || undefined}
                    onClick={() => setSelected(v.version)}
                  >
                    <Group justify="space-between" wrap="nowrap">
                      <Text fw={600} size="sm">
                        Версия {v.version}
                      </Text>
                      {v.version === activeVersion && (
                        <Badge size="xs" color="green" variant="light">
                          работает
                        </Badge>
                      )}
                    </Group>
                    <Text size="xs" c="dimmed">
                      {formatDateTime(v.created_at)} · {v.created_by}
                    </Text>
                  </UnstyledButton>
                );
              })}
              {latestVersion > versions.length && (
                <Text size="xs" c="dimmed">
                  Показаны последние {versions.length} версий
                </Text>
              )}
            </Stack>
          </ScrollArea.Autosize>
          {picked ? (
            <VersionPreview
              version={picked}
              currentGraph={currentGraph}
              blocks={blocks}
              onRestore={() => restore(picked)}
            />
          ) : (
            !isMobile && (
              <Text size="sm" c="dimmed" maw={300}>
                Выберите версию, чтобы посмотреть схему и чем она отличается от текущей.
              </Text>
            )
          )}
        </Group>
      )}
    </Drawer>
  );
}

function VersionPreview({
  version,
  currentGraph,
  blocks,
  onRestore,
}: {
  version: AutomationVersionDetail;
  currentGraph: Graph;
  blocks: BlockDefinition[];
  onRestore: () => void;
}) {
  const diff = useMemo(() => diffGraphs(version.graph, currentGraph), [version, currentGraph]);
  const summary = diff.same
    ? "Совпадает с текущей схемой."
    : [
        diff.changed > 0 && `изменено блоков: ${diff.changed}`,
        diff.onlyInVersion > 0 && `вернётся блоков: ${diff.onlyInVersion}`,
        diff.onlyInCurrent > 0 && `пропадёт блоков: ${diff.onlyInCurrent}`,
        diff.edgesChanged && "другие связи",
      ]
        .filter(Boolean)
        .join(" · ");

  return (
    <Stack gap="sm" style={{ flex: 1, minWidth: 0 }}>
      <Group justify="space-between" wrap="wrap" gap="xs">
        <Text fw={600}>Версия {version.version}</Text>
        <Button size="xs" onClick={onRestore} disabled={diff.same}>
          Вернуть эту версию
        </Button>
      </Group>
      <Alert color={diff.same ? "gray" : "yellow"} p="xs">
        <Text size="sm">По сравнению с текущей схемой: {summary}</Text>
      </Alert>
      <Group gap="md">
        <Group gap={6}>
          <span className="aa-legend aa-legend--changed" /> <Text size="xs">изменён</Text>
        </Group>
        <Group gap={6}>
          <span className="aa-legend aa-legend--added" /> <Text size="xs">есть только в версии</Text>
        </Group>
      </Group>
      <GraphPreview graph={version.graph} blocks={blocks} marks={diff.versionMarks} />
    </Stack>
  );
}
