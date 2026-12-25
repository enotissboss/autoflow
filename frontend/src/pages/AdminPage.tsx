import { Accordion, Badge, Button, Group, Pagination, Stack, Table, Text, TextInput } from "@mantine/core";
import { useMediaQuery } from "@mantine/hooks";
import { notifications } from "@mantine/notifications";
import { useState } from "react";
import { userMessage } from "../api/errors";
import { useApproveUser, useBlockUser, useAdminUsers, useSystemCheck } from "../api/queries/admin";
import { useMe } from "../api/queries/auth";
import type { AdminUser, UserStatus } from "../api/types";
import { confirmAction } from "../components/ConfirmDialog";
import { EmptyState } from "../components/EmptyState";
import { PageHeader } from "../components/PageHeader";
import { QueryState } from "../components/QueryState";
import { formatDateTime, pageToOffset, totalPages } from "../lib/format";
import { useDebounced } from "../lib/useDebounced";
import { ArchiveSection } from "./ArchiveSection";
import { AdminsSection } from "./AdminsSection";
import { useAdminMode } from "../app/adminMode";

const LIMIT = 20;
const SECTIONS: { value: UserStatus; label: string; empty: string }[] = [
  { value: "pending", label: "Новые заявки", empty: "Новых заявок нет" },
  { value: "active", label: "Текущие пользователи", empty: "Активных пользователей нет" },
  { value: "blocked", label: "Заблокированные", empty: "Заблокированных нет" },
];

/** Админка: разделы раскрываются по кнопке — заявки, пользователи, заблокированные, проверка системы, архив схем. */
export function AdminPage() {
  const { superadmin } = useAdminMode();
  return (
    <>
      <PageHeader title="Админка" />
      <Accordion multiple defaultValue={["pending"]} variant="separated" chevronPosition="left">
        {SECTIONS.map((s) => (
          <UsersSection key={s.value} {...s} />
        ))}
        <SystemCheckSection />
        <ArchiveSection />
        {superadmin && <AdminsSection />}
      </Accordion>
    </>
  );
}

function UsersSection({ value, label, empty }: { value: UserStatus; label: string; empty: string }) {
  const isMobile = !!useMediaQuery("(max-width: 48em)");
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const q = useDebounced(search.trim());
  const users = useAdminUsers({
    status: value,
    search: q || undefined,
    limit: LIMIT,
    offset: pageToOffset(page, LIMIT),
  });
  const total = q ? undefined : users.data?.total;

  return (
    <Accordion.Item value={value}>
      <Accordion.Control>
        <Group gap="xs">
          <Text fw={500}>{label}</Text>
          {total !== undefined && (
            <Badge size="sm" variant="light" color={value === "pending" && total > 0 ? "red" : "gray"}>
              {total}
            </Badge>
          )}
        </Group>
      </Accordion.Control>
      <Accordion.Panel>
        <TextInput
          placeholder="Поиск по имени или @username"
          aria-label={`Поиск: ${label}`}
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
          empty={<EmptyState title={q ? "Никого не нашли" : empty} />}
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
      </Accordion.Panel>
    </Accordion.Item>
  );
}

/** «Проверка системы»: подключения, executor, триггеры, запуски — по кнопке, без ssh на сервер. */
function SystemCheckSection() {
  const check = useSystemCheck();
  const data = check.data;
  return (
    <Accordion.Item value="system">
      <Accordion.Control>
        <Group gap="xs">
          <Text fw={500}>Проверка системы</Text>
          {data && (
            <Badge size="sm" variant="light" color={data.ok ? "green" : "red"}>
              {data.ok ? "всё работает" : "есть проблемы"}
            </Badge>
          )}
        </Group>
      </Accordion.Control>
      <Accordion.Panel>
        <Stack gap="sm">
          <Group gap="sm">
            <Button onClick={() => check.refetch()} loading={check.isFetching}>
              {data ? "Проверить ещё раз" : "Проверить"}
            </Button>
            {data && (
              <Text size="sm" c="dimmed">
                Проверено {formatDateTime(data.checked_at)}
              </Text>
            )}
          </Group>
          {check.error && (
            <Text size="sm" c="red">
              Проверка не выполнилась: {userMessage(check.error)}
            </Text>
          )}
          {data?.checks.map((c) => (
            <div key={c.key}>
              <Text size="sm">
                {c.ok ? "✅" : "❌"} <b>{c.title}</b> — {c.message}
              </Text>
              {c.details.map((d) => (
                <Text key={d} size="xs" c="dimmed" pl={26}>
                  {d}
                </Text>
              ))}
            </div>
          ))}
        </Stack>
      </Accordion.Panel>
    </Accordion.Item>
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
          {user.role === "superadmin" ? " · главный владелец" : user.role === "admin" ? " · админ" : ""}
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
