import { Accordion, Badge, Button, Group, Modal, Pagination, Stack, Table, Text, TextInput } from "@mantine/core";
import { notifications } from "@mantine/notifications";
import { useState } from "react";
import { userMessage } from "../api/errors";
import { useArchive, useArchivedSchema, useDeleteArchived, useRestoreArchived } from "../api/queries/admin";
import { useBlocks } from "../api/queries/blocks";
import type { ArchivedSchema, ArchivedSchemaDetail } from "../api/types";
import { confirmAction } from "../components/ConfirmDialog";
import { EmptyState } from "../components/EmptyState";
import { QueryState } from "../components/QueryState";
import { metaOf } from "../features/flow-editor/blockMeta";
import { formatDateTime, pageToOffset, totalPages } from "../lib/format";
import { useDebounced } from "../lib/useDebounced";

const LIMIT = 20;
const REASON: Record<ArchivedSchema["reason"], string> = {
  automation: "удалили автоматизацию",
  group: "удалили группу",
  user: "удалили владельца",
  legacy: "удалена раньше",
};

type ArchivedNode = { id: string; type: string; version: number };

/** «Архив схем»: схемы удалённых автоматизаций — просмотр, JSON, вернуть владельцу, удалить насовсем. */
export function ArchiveSection() {
  const [opened, setOpened] = useState(false);
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const [viewId, setViewId] = useState<string | null>(null);
  const q = useDebounced(search.trim());
  const archive = useArchive(
    { search: q || undefined, limit: LIMIT, offset: pageToOffset(page, LIMIT) },
    { enabled: opened },
  );

  return (
    <Accordion.Item value="archive">
      <Accordion.Control onClick={() => setOpened(true)}>
        <Group gap="xs">
          <Text fw={500}>Архив схем</Text>
          {archive.data && !q && (
            <Badge size="sm" variant="light" color="gray">
              {archive.data.total}
            </Badge>
          )}
        </Group>
      </Accordion.Control>
      <Accordion.Panel>
        <TextInput
          placeholder="Поиск по названию, владельцу или группе"
          aria-label="Поиск в архиве"
          value={search}
          onChange={(e) => {
            setSearch(e.currentTarget.value);
            setPage(1);
          }}
          mb="md"
          maw={360}
        />
        <QueryState
          query={archive}
          isEmpty={(d) => d.items.length === 0}
          empty={<EmptyState title={q ? "Ничего не нашли" : "Архив пуст"} />}
        >
          {(d) => (
            <Stack>
              <Table.ScrollContainer minWidth={640}>
                <Table striped highlightOnHover className="af-cards">
                  <Table.Thead>
                    <Table.Tr>
                      <Table.Th>Схема</Table.Th>
                      <Table.Th>Владелец</Table.Th>
                      <Table.Th>Удалена</Table.Th>
                      <Table.Th />
                    </Table.Tr>
                  </Table.Thead>
                  <Table.Tbody>
                    {d.items.map((s) => (
                      <Table.Tr key={s.id}>
                        <Table.Td data-primary>
                          <Text fw={500}>{s.name}</Text>
                          {s.group_name && (
                            <Text size="xs" c="dimmed">
                              Группа «{s.group_name}»
                            </Text>
                          )}
                        </Table.Td>
                        <Table.Td>{s.owner_name || "—"}</Table.Td>
                        <Table.Td>
                          <Text size="sm">{formatDateTime(s.deleted_at)}</Text>
                          <Text size="xs" c="dimmed">
                            {REASON[s.reason]}
                            {s.deleted_by_name ? ` · ${s.deleted_by_name}` : ""}
                          </Text>
                        </Table.Td>
                        <Table.Td>
                          <Button size="xs" variant="light" onClick={() => setViewId(s.id)}>
                            Открыть
                          </Button>
                        </Table.Td>
                      </Table.Tr>
                    ))}
                  </Table.Tbody>
                </Table>
              </Table.ScrollContainer>
              {d.total > LIMIT && <Pagination total={totalPages(d.total, LIMIT)} value={page} onChange={setPage} />}
            </Stack>
          )}
        </QueryState>
        <ArchivedSchemaModal archiveId={viewId} onClose={() => setViewId(null)} />
      </Accordion.Panel>
    </Accordion.Item>
  );
}

function download(s: ArchivedSchemaDetail) {
  const blob = new Blob([JSON.stringify(s, null, 2)], { type: "application/json" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `${s.name.replace(/[\\/:*?"<>|]+/g, "_") || "schema"}.json`;
  a.click();
  URL.revokeObjectURL(url);
}

function ArchivedSchemaModal({ archiveId, onClose }: { archiveId: string | null; onClose: () => void }) {
  const detail = useArchivedSchema(archiveId);
  const blocks = useBlocks();
  const restore = useRestoreArchived();
  const remove = useDeleteArchived();
  const titleOf = (n: ArchivedNode) => {
    const def = blocks.data?.find((b) => b.type === n.type && b.version === n.version);
    return def ? metaOf(def).title : n.type;
  };

  const doRestore = async (s: ArchivedSchemaDetail) => {
    const ok = await confirmAction({
      title: "Вернуть схему владельцу?",
      message: `У ${s.owner_name} появится выключенная автоматизация «${s.name}» без истории и подключений.`,
      confirmLabel: "Вернуть",
      danger: false,
    });
    if (!ok) return;
    restore.mutate(s.id, {
      onSuccess: () => notifications.show({ message: "Схема возвращена владельцу" }),
      onError: (e) => notifications.show({ color: "red", title: "Не получилось", message: userMessage(e) }),
    });
  };

  const doDelete = async (s: ArchivedSchemaDetail) => {
    const ok = await confirmAction({
      title: "Удалить из архива насовсем?",
      message: `Схему «${s.name}» нельзя будет вернуть. Действие запишется в журнал.`,
      confirmLabel: "Удалить насовсем",
    });
    if (!ok) return;
    remove.mutate(s.id, {
      onSuccess: () => {
        notifications.show({ message: "Схема удалена из архива" });
        onClose();
      },
      onError: (e) => notifications.show({ color: "red", title: "Не получилось", message: userMessage(e) }),
    });
  };

  return (
    <Modal opened={!!archiveId} onClose={onClose} title="Схема из архива" size="lg">
      <QueryState query={detail}>
        {(s) => {
          const nodes = (s.graph as { nodes?: ArchivedNode[] }).nodes ?? [];
          return (
            <Stack gap="sm">
              <div>
                <Text fw={600}>{s.name}</Text>
                {s.description && (
                  <Text size="sm" c="dimmed">
                    {s.description}
                  </Text>
                )}
                <Text size="xs" c="dimmed">
                  Владелец: {s.owner_name || "—"}
                  {s.group_name ? ` · группа «${s.group_name}»` : ""} · удалена {formatDateTime(s.deleted_at)}
                </Text>
              </div>
              <Text size="sm" fw={500}>
                Блоки ({nodes.length})
              </Text>
              <Stack gap={4}>
                {nodes.map((n) => (
                  <Text key={n.id} size="sm">
                    {titleOf(n)}
                    {s.credentials
                      .filter((c) => c.node_id === n.id)
                      .map((c) => (
                        <Text key={c.field} span size="xs" c="dimmed">
                          {" "}
                          · было подключение «{c.name}» ({c.type})
                        </Text>
                      ))}
                  </Text>
                ))}
              </Stack>
              <Group justify="space-between" mt="sm">
                <Button variant="default" onClick={() => download(s)}>
                  Скачать JSON
                </Button>
                <Group gap="xs">
                  <Button variant="light" color="red" onClick={() => doDelete(s)} loading={remove.isPending}>
                    Удалить насовсем
                  </Button>
                  <Button onClick={() => doRestore(s)} loading={restore.isPending} disabled={!s.owner_id}>
                    Вернуть владельцу
                  </Button>
                </Group>
              </Group>
            </Stack>
          );
        }}
      </QueryState>
    </Modal>
  );
}
