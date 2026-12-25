import { Accordion, ActionIcon, Badge, Button, Group, Menu, Select, Stack, Table, Text, TextInput } from "@mantine/core";
import { notifications } from "@mantine/notifications";
import { useState } from "react";
import { userMessage } from "../api/errors";
import { useAdminUsers, useAdmins, useOfferSuperadmin, useSetAdminRole } from "../api/queries/admin";
import type { User } from "../api/types";
import { confirmAction } from "../components/ConfirmDialog";
import { QueryState } from "../components/QueryState";
import { useDebounced } from "../lib/useDebounced";

const fail = (e: unknown) => notifications.show({ color: "red", title: "Не получилось", message: userMessage(e) });

/**
 * «Администраторы» — только главному владельцу (ТЗ «удобство», п. 2): назначить и снять
 * администратора, передать главное владение (новый подтверждает сам).
 */
export function AdminsSection() {
  const [opened, setOpened] = useState(false);
  const admins = useAdmins(opened);
  const setRole = useSetAdminRole();
  const offer = useOfferSuperadmin();
  const [search, setSearch] = useState("");
  const q = useDebounced(search.trim());
  const candidates = useAdminUsers({ status: "active", search: q || undefined, limit: 20 }, { enabled: opened && !!q });
  const [heir, setHeir] = useState("");

  const remove = async (u: User) => {
    const ok = await confirmAction({
      title: `Снять администратора ${u.name}?`,
      message: "Он(а) останется пользователем со своими автоматизациями и группами.",
      confirmLabel: "Снять",
    });
    if (ok) setRole.mutate({ userId: u.id, admin: false }, { onError: fail });
  };
  const add = (userId: string | null) =>
    userId &&
    setRole.mutate(
      { userId, admin: true },
      {
        onSuccess: (u) => {
          notifications.show({ message: `${(u as User).name} теперь администратор` });
          setSearch("");
        },
        onError: fail,
      },
    );
  const pass = async () => {
    const name = heir.trim().replace(/^@/, "");
    if (!name) return;
    const ok = await confirmAction({
      title: `Передать главное владение @${name}?`,
      message: "Он(а) получит предложение в Telegram и примет его на сайте. Вы останетесь администратором.",
      confirmLabel: "Предложить",
    });
    if (ok)
      offer.mutate(name, {
        onSuccess: () => {
          notifications.show({ message: "Предложение отправлено" });
          setHeir("");
        },
        onError: fail,
      });
  };

  return (
    <Accordion.Item value="admins">
      <Accordion.Control onClick={() => setOpened(true)}>
        <Text fw={500}>Администраторы</Text>
      </Accordion.Control>
      <Accordion.Panel>
        <Stack>
          <QueryState query={admins}>
            {(list) => (
              <Table>
                <Table.Tbody>
                  {list.map((u) => (
                    <Table.Tr key={u.id}>
                      <Table.Td>
                        <Text size="sm" fw={500}>
                          {u.name}
                        </Text>
                        <Text size="xs" c="dimmed">
                          {u.username ? `@${u.username}` : "без @username"}
                        </Text>
                      </Table.Td>
                      <Table.Td>
                        <Group gap={6}>
                          <Badge variant="light" color={u.role === "superadmin" ? "yellow" : "gray"}>
                            {u.role === "superadmin" ? "главный владелец" : "администратор"}
                          </Badge>
                          {u.superadmin_offer && (
                            <Badge variant="outline" color="yellow">
                              ждём согласия
                            </Badge>
                          )}
                        </Group>
                      </Table.Td>
                      <Table.Td w={40}>
                        {u.role === "admin" && (
                          <Menu position="bottom-end" withinPortal>
                            <Menu.Target>
                              <ActionIcon variant="subtle" aria-label={`Действия: ${u.name}`}>
                                ⋯
                              </ActionIcon>
                            </Menu.Target>
                            <Menu.Dropdown>
                              <Menu.Item color="red" onClick={() => remove(u)}>
                                Снять администратора
                              </Menu.Item>
                            </Menu.Dropdown>
                          </Menu>
                        )}
                      </Table.Td>
                    </Table.Tr>
                  ))}
                </Table.Tbody>
              </Table>
            )}
          </QueryState>
          <Select
            label="Назначить администратора"
            placeholder="Начните вводить имя или @username"
            searchable
            searchValue={search}
            onSearchChange={setSearch}
            data={(candidates.data?.items ?? [])
              .filter((u) => u.role === "user")
              .map((u) => ({ value: u.id, label: u.username ? `${u.name} · @${u.username}` : u.name }))}
            onChange={add}
            value={null}
            nothingFoundMessage={q ? "Никого не нашли среди активных пользователей" : undefined}
            maw={420}
          />
          <Group align="flex-end">
            <TextInput
              label="Передать главное владение"
              description="Только другому администратору; он подтвердит сам"
              placeholder="@username"
              value={heir}
              onChange={(e) => setHeir(e.currentTarget.value)}
              maw={260}
            />
            <Button variant="light" color="yellow" onClick={pass} loading={offer.isPending} disabled={!heir.trim()}>
              Предложить
            </Button>
          </Group>
        </Stack>
      </Accordion.Panel>
    </Accordion.Item>
  );
}
