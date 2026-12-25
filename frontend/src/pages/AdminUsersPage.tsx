import { Button, Group, Pagination, Stack, Table, Tabs, Text, TextInput } from "@mantine/core";
import { useMediaQuery } from "@mantine/hooks";
import { notifications } from "@mantine/notifications";
import { useState } from "react";
import { userMessage } from "../api/errors";
import { useApproveUser, useBlockUser, useAdminUsers } from "../api/queries/admin";
import { useMe } from "../api/queries/auth";
import type { AdminUser, UserStatus } from "../api/types";
import { confirmAction } from "../components/ConfirmDialog";
import { EmptyState } from "../components/EmptyState";
import { PageHeader } from "../components/PageHeader";
import { QueryState } from "../components/QueryState";
import { formatDateTime, pageToOffset, totalPages } from "../lib/format";
import { useDebounced } from "../lib/useDebounced";

const LIMIT = 20;
const TABS: { value: UserStatus; label: string; empty: string }[] = [
  { value: "pending", label: "Заявки", empty: "Новых заявок нет" },
  { value: "active", label: "Активные", empty: "Активных пользователей нет" },
  { value: "blocked", label: "Заблокированные", empty: "Заблокированных нет" },
];

export function AdminUsersPage() {
  const isMobile = !!useMediaQuery("(max-width: 48em)");
  const [status, setStatus] = useState<UserStatus>("pending");
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const q = useDebounced(search.trim());
  const users = useAdminUsers({
    status,
    search: q || undefined,
    limit: LIMIT,
    offset: pageToOffset(page, LIMIT),
  });
  const tab = TABS.find((t) => t.value === status)!;

  return (
    <>
      <PageHeader title="Пользователи" />
      <Tabs
        value={status}
        onChange={(v) => {
          setStatus((v as UserStatus) ?? "pending");
          setPage(1);
        }}
        mb="md"
      >
        <Tabs.List>
          {TABS.map((t) => (
            <Tabs.Tab key={t.value} value={t.value}>
              {t.label}
            </Tabs.Tab>
          ))}
        </Tabs.List>
      </Tabs>
      <TextInput
        placeholder="Поиск по имени или @username"
        value={search}
        onChange={(e) => {
          setSearch(e.currentTarget.value);
          setPage(1);
        }}
        mb="md"
        maw={360}
      />
      <QueryState
        query={users}
        isEmpty={(d) => d.items.length === 0}
        empty={<EmptyState title={q ? "Никого не нашли" : tab.empty} />}
      >
        {(d) => (
          <Stack>
            <Table.ScrollContainer minWidth={isMobile ? 0 : 720}>
              <Table striped highlightOnHover className="af-cards">
                <Table.Thead>
                  <Table.Tr>
                    <Table.Th>Пользователь</Table.Th>
                    <Table.Th>Telegram ID</Table.Th>
                    <Table.Th>Заявка</Table.Th>
                    <Table.Th>Последний вход</Table.Th>
                    <Table.Th>Решение</Table.Th>
                    <Table.Th>Автоматизаций</Table.Th>
                    <Table.Th />
                  </Table.Tr>
                </Table.Thead>
                <Table.Tbody>
                  {d.items.map((u) => (
                    <UserRow key={u.id} user={u} />
                  ))}
                </Table.Tbody>
              </Table>
            </Table.ScrollContainer>
            {d.total > LIMIT && (
              <Pagination total={totalPages(d.total, LIMIT)} value={page} onChange={setPage} />
            )}
          </Stack>
        )}
      </QueryState>
    </>
  );
}

function UserRow({ user }: { user: AdminUser }) {
  const me = useMe();
  const approve = useApproveUser();
  const block = useBlockUser();
  const isSelf = me.data?.id === user.id;

  const onApprove = () =>
    approve.mutate(user.id, {
      onSuccess: () => notifications.show({ color: "green", message: `Доступ открыт: ${user.name}` }),
      onError: (e) => notifications.show({ color: "red", message: userMessage(e) }),
    });

  const onBlock = async () => {
    const isRequest = user.status === "pending";
    const ok = await confirmAction({
      title: isRequest ? "Отклонить заявку?" : "Заблокировать пользователя?",
      message: isRequest
        ? `${user.name} не получит доступ к сервису.`
        : `Сессии ${user.name} завершатся, а его активные автоматизации выключатся.`,
      confirmLabel: isRequest ? "Отклонить" : "Заблокировать",
    });
    if (!ok) return;
    block.mutate(user.id, {
      onSuccess: () => notifications.show({ message: `Пользователь заблокирован: ${user.name}` }),
      onError: (e) => notifications.show({ color: "red", message: userMessage(e) }),
    });
  };

  return (
    <Table.Tr>
      <Table.Td data-primary>
        <Text size="sm" fw={500}>
          {user.name}
          {user.role === "admin" ? " · админ" : ""}
        </Text>
        <Text size="xs" c="dimmed">
          {user.username ? `@${user.username}` : "без username"}
        </Text>
      </Table.Td>
      <Table.Td data-label="Telegram ID">{user.telegram_id}</Table.Td>
      <Table.Td data-label="Заявка">{formatDateTime(user.created_at)}</Table.Td>
      <Table.Td data-label="Последний вход">{formatDateTime(user.last_login_at)}</Table.Td>
      <Table.Td data-label="Решение">
        {user.decided_at ? (
          <Text size="xs">
            {formatDateTime(user.decided_at)}
            {user.decided_by ? `, ${user.decided_by}` : ""}
          </Text>
        ) : (
          "—"
        )}
      </Table.Td>
      <Table.Td data-label="Автоматизаций">{user.automations_count}</Table.Td>
      <Table.Td data-actions>
        <Group gap="xs" justify="flex-end" wrap="nowrap">
          {user.status !== "active" && (
            <Button size="xs" color="green" onClick={onApprove} loading={approve.isPending}>
              Одобрить
            </Button>
          )}
          {user.status !== "blocked" && !isSelf && (
            <Button size="xs" color="red" variant="light" onClick={onBlock} loading={block.isPending}>
              {user.status === "pending" ? "Отклонить" : "Заблокировать"}
            </Button>
          )}
        </Group>
      </Table.Td>
    </Table.Tr>
  );
}
