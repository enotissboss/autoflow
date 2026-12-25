import {
  ActionIcon,
  Avatar,
  Badge,
  Button,
  Card,
  Group,
  Menu,
  Modal,
  NumberInput,
  Select,
  Stack,
  Switch,
  Table,
  Tabs,
  Text,
  TextInput,
  Textarea,
  Title,
} from "@mantine/core";
import { CopyButton } from "../components/CopyButton";
import { notifications } from "@mantine/notifications";
import { useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { userMessage } from "../api/errors";
import { useMe } from "../api/queries/auth";
import {
  memberAvatarUrl,
  useAcceptOwnership,
  useAppointOwner,
  useGroupAudit,
  useCreateInvite,
  useDeleteGroup,
  useGroup,
  useInvites,
  useOfferOwnership,
  useRemoveMember,
  useRevokeInvite,
  useSetMemberRole,
  useUpdateGroup,
} from "../api/queries/groups";
import type { GroupDetail, GroupMember } from "../api/types";
import { useAdminMode } from "../app/adminMode";
import { ROLE_LABEL } from "../app/roles";
import { setSpace } from "../app/space";
import { confirmAction } from "../components/ConfirmDialog";
import { PageHeader } from "../components/PageHeader";
import { QueryState } from "../components/QueryState";
import { formatDateTime } from "../lib/format";

const fail = (e: unknown) => notifications.show({ color: "red", title: "Не получилось", message: userMessage(e) });

/** Группа: участники и роли, ссылки-приглашения, передача владения, настройки и удаление. */
export function GroupPage() {
  const { id } = useParams();
  const group = useGroup(id);
  return (
    <QueryState query={group}>
      {(g) => (
        <>
          <PageHeader title={`Группа «${g.name}»`} />
          <Stack gap="lg" maw={900}>
            <GroupPanel group={g} />
          </Stack>
        </>
      )}
    </QueryState>
  );
}

/**
 * Группа по вкладкам: участники, приглашения, настройки, журнал (ТЗ «удобство», п. 5).
 * Та же панель — на странице группы и в боковой панели у переключателя пространства.
 * Не владелец видит только участников (и «Выйти»).
 */
export function GroupPanel({ group }: { group: GroupDetail }) {
  const adminMode = useAdminMode().on;
  const owner = group.my_role === "owner";
  const auditAllowed = owner || adminMode;
  return (
    <Stack gap="md">
      <OwnershipOffer group={group} />
      <Tabs defaultValue="members" keepMounted={false}>
        <Tabs.List mb="md">
          <Tabs.Tab value="members">Участники · {group.members.length}</Tabs.Tab>
          {owner && <Tabs.Tab value="invite">Пригласить</Tabs.Tab>}
          {owner && <Tabs.Tab value="settings">Настройки</Tabs.Tab>}
          {auditAllowed && <Tabs.Tab value="audit">Журнал</Tabs.Tab>}
        </Tabs.List>
        <Tabs.Panel value="members">
          <Members group={group} />
        </Tabs.Panel>
        {owner && (
          <Tabs.Panel value="invite">
            <Invites group={group} />
          </Tabs.Panel>
        )}
        {owner && (
          <Tabs.Panel value="settings">
            <Settings group={group} />
          </Tabs.Panel>
        )}
        {auditAllowed && (
          <Tabs.Panel value="audit">
            <Audit group={group} autoOpen />
          </Tabs.Panel>
        )}
      </Tabs>
    </Stack>
  );
}

function OwnershipOffer({ group }: { group: GroupDetail }) {
  const me = useMe();
  const accept = useAcceptOwnership(group.id);
  const offer = useOfferOwnership(group.id);
  if (!group.pending_owner_id) return null;
  const pending = group.members.find((m) => m.user_id === group.pending_owner_id);
  if (group.pending_owner_id === me.data?.id) {
    return (
      <Card withBorder bg="var(--mantine-color-yellow-light)">
        <Text fw={500}>{group.owner_name} предлагает вам стать владельцем группы.</Text>
        <Text size="sm" c="dimmed" mb="sm">
          К вам перейдут подключения группы, приглашения и удаление. {group.owner_name} станет редактором.
        </Text>
        <Button
          onClick={() =>
            accept.mutate(undefined, {
              onSuccess: () => notifications.show({ message: "Теперь вы владелец группы" }),
              onError: fail,
            })
          }
          loading={accept.isPending}
        >
          Принять владение
        </Button>
      </Card>
    );
  }
  if (group.my_role !== "owner") return null;
  return (
    <Card withBorder>
      <Group justify="space-between">
        <Text size="sm">Владение предложено: {pending?.name ?? "участнику"}. Ждём подтверждения.</Text>
        <Button variant="default" size="xs" onClick={() => offer.mutate(null, { onError: fail })}>
          Отменить
        </Button>
      </Group>
    </Card>
  );
}

function Members({ group }: { group: GroupDetail }) {
  const me = useMe();
  const adminMode = useAdminMode().on;
  const navigate = useNavigate();
  const setRole = useSetMemberRole(group.id);
  const remove = useRemoveMember(group.id);
  const offer = useOfferOwnership(group.id);
  const appoint = useAppointOwner(group.id);
  const isOwner = group.my_role === "owner";
  // Владельца заблокировали: администратор назначает нового (его подключения не переходят).
  const canAppoint = group.owner_blocked && adminMode;
  const doAppoint = async (m: GroupMember) => {
    const ok = await confirmAction({
      title: `Назначить ${m.name} владельцем?`,
      message: "Подключения прежнего владельца удалятся — новый владелец добавит свои.",
      confirmLabel: "Назначить",
    });
    if (ok) appoint.mutate(m.user_id, { onError: fail });
  };

  const exclude = async (m: GroupMember) => {
    const ok = await confirmAction({
      title: `Исключить ${m.name}?`,
      message: "Автоматизации, которые он(а) создал(а), останутся в группе.",
      confirmLabel: "Исключить",
    });
    if (ok) remove.mutate(m.user_id, { onError: fail });
  };
  const leave = async () => {
    const ok = await confirmAction({
      title: "Выйти из группы?",
      message: "Вы перестанете видеть её автоматизации. Вернуться можно только по новой ссылке.",
      confirmLabel: "Выйти",
    });
    if (!ok || !me.data) return;
    remove.mutate(me.data.id, {
      onSuccess: () => {
        setSpace(null);
        navigate("/automations");
      },
      onError: fail,
    });
  };
  const passOwnership = async (m: GroupMember) => {
    const ok = await confirmAction({
      title: `Передать владение ${m.name}?`,
      message: "Вместе с владением перейдут подключения группы. Передача случится, когда он(а) подтвердит.",
      confirmLabel: "Предложить",
      danger: false,
    });
    if (ok)
      offer.mutate(m.user_id, {
        onSuccess: () => notifications.show({ message: "Предложение отправлено в Telegram" }),
        onError: fail,
      });
  };

  return (
    <Card withBorder>
      <Group justify="space-between" mb="sm">
        <Title order={4}>Участники · {group.members.length} из 20</Title>
        {group.owner_blocked && (
          <Badge color="red" variant="light">
            владелец заблокирован
          </Badge>
        )}
        {!isOwner && group.members.some((m) => m.user_id === me.data?.id) && (
          <Button variant="subtle" color="red" size="xs" onClick={leave}>
            Выйти из группы
          </Button>
        )}
      </Group>
      <Table.ScrollContainer minWidth={520}>
        <Table>
          <Table.Tbody>
            {group.members.map((m) => (
              <Table.Tr key={m.user_id}>
                <Table.Td>
                  <Group gap="sm" wrap="nowrap">
                    <Avatar src={memberAvatarUrl(group.id, m.user_id)} name={m.name} color="initials" size={32} radius="xl" />
                    <div>
                      <Text size="sm" fw={500}>
                        {m.name}
                        {m.user_id === me.data?.id ? " (вы)" : ""}
                      </Text>
                      <Text size="xs" c="dimmed">
                        {m.username ? `@${m.username} · ` : ""}с {formatDateTime(m.joined_at)}
                      </Text>
                    </div>
                  </Group>
                </Table.Td>
                <Table.Td w={170}>
                  {isOwner && m.role !== "owner" ? (
                    <Select
                      size="xs"
                      aria-label={`Роль: ${m.name}`}
                      data={[
                        { value: "editor", label: "редактор" },
                        { value: "viewer", label: "наблюдатель" },
                      ]}
                      value={m.role}
                      allowDeselect={false}
                      onChange={(v) =>
                        v && setRole.mutate({ userId: m.user_id, role: v as "editor" | "viewer" }, { onError: fail })
                      }
                    />
                  ) : (
                    <Badge variant="light" color={m.role === "owner" ? "blue" : "gray"}>
                      {ROLE_LABEL[m.role]}
                    </Badge>
                  )}
                </Table.Td>
                <Table.Td w={40}>
                  {canAppoint && m.role !== "owner" && (
                    <Button size="xs" variant="light" onClick={() => doAppoint(m)}>
                      Назначить владельцем
                    </Button>
                  )}
                  {isOwner && m.role !== "owner" && (
                    <Menu position="bottom-end" withinPortal>
                      <Menu.Target>
                        <ActionIcon variant="subtle" aria-label={`Действия: ${m.name}`}>
                          ⋯
                        </ActionIcon>
                      </Menu.Target>
                      <Menu.Dropdown>
                        <Menu.Item onClick={() => passOwnership(m)}>Передать владение…</Menu.Item>
                        <Menu.Item color="red" onClick={() => exclude(m)}>
                          Исключить
                        </Menu.Item>
                      </Menu.Dropdown>
                    </Menu>
                  )}
                </Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      </Table.ScrollContainer>
    </Card>
  );
}

function Invites({ group }: { group: GroupDetail }) {
  const invites = useInvites(group.id, true);
  const create = useCreateInvite(group.id);
  const revoke = useRevokeInvite(group.id);
  const [role, setRole] = useState<"editor" | "viewer">("editor");
  const [uses, setUses] = useState<number>(1);
  const [link, setLink] = useState<string | null>(null);

  const make = () =>
    create.mutate(
      { role, max_uses: uses },
      {
        onSuccess: (inv) => setLink(`${window.location.origin}/invite/${(inv as { token: string }).token}`),
        onError: fail,
      },
    );

  return (
    <Card withBorder>
      <Title order={4} mb={4}>
        Пригласить
      </Title>
      <Text size="sm" c="dimmed" mb="sm">
        Ссылка работает 7 дней или до отзыва. Вступить могут только пользователи, которым уже открыт доступ к AutoFlow.
      </Text>
      <Group align="flex-end" mb="sm">
        <Select
          label="Роль"
          data={[
            { value: "editor", label: "редактор — правит и публикует" },
            { value: "viewer", label: "наблюдатель — только смотрит" },
          ]}
          value={role}
          allowDeselect={false}
          onChange={(v) => v && setRole(v as "editor" | "viewer")}
          w={280}
        />
        <NumberInput label="Сколько человек" min={1} max={20} value={uses} onChange={(v) => setUses(Number(v) || 1)} w={140} />
        <Button onClick={make} loading={create.isPending}>
          Создать ссылку
        </Button>
      </Group>
      {link && (
        <Card withBorder bg="var(--mantine-color-default-hover)" mb="sm">
          <Text size="sm" mb={6}>
            Ссылка показывается один раз — скопируйте и отправьте её:
          </Text>
          <Group wrap="nowrap">
            <TextInput value={link} readOnly style={{ flex: 1 }} onFocus={(e) => e.currentTarget.select()} />
            <CopyButton value={link}>
              {({ copied, copy }) => <Button onClick={copy}>{copied ? "Скопировано" : "Копировать"}</Button>}
            </CopyButton>
          </Group>
        </Card>
      )}
      {(invites.data?.length ?? 0) > 0 && (
        <Stack gap={4}>
          <Text size="sm" fw={500}>
            Действующие ссылки
          </Text>
          {invites.data!.map((i) => (
            <Group key={i.id} justify="space-between">
              <Text size="sm">
                {ROLE_LABEL[i.role]} · вступило {i.uses} из {i.max_uses} · до {formatDateTime(i.expires_at)}
              </Text>
              <Button variant="subtle" color="red" size="xs" onClick={() => revoke.mutate(i.id, { onError: fail })}>
                Отозвать
              </Button>
            </Group>
          ))}
        </Stack>
      )}
    </Card>
  );
}

function Settings({ group }: { group: GroupDetail }) {
  const update = useUpdateGroup(group.id);
  const del = useDeleteGroup(group.id);
  const navigate = useNavigate();
  const [name, setName] = useState(group.name);
  const [description, setDescription] = useState(group.description);
  const [deleting, setDeleting] = useState(false);
  const [typed, setTyped] = useState("");
  const changed = name.trim() !== group.name || description.trim() !== group.description;

  return (
    <Card withBorder>
      <Title order={4} mb="sm">
        Настройки группы
      </Title>
      <Stack>
        <TextInput label="Название" value={name} maxLength={100} onChange={(e) => setName(e.currentTarget.value)} />
        <Textarea
          label="Описание"
          value={description}
          maxLength={500}
          autosize
          minRows={2}
          onChange={(e) => setDescription(e.currentTarget.value)}
        />
        <Group>
          <Button
            disabled={!changed || !name.trim()}
            loading={update.isPending}
            onClick={() =>
              update.mutate(
                { name: name.trim(), description: description.trim() },
                { onSuccess: () => notifications.show({ message: "Сохранено" }), onError: fail },
              )
            }
          >
            Сохранить
          </Button>
        </Group>
        <Switch
          label="Сообщать мне в Telegram о каждой публикации версии"
          checked={group.notify_publish}
          onChange={(e) => update.mutate({ notify_publish: e.currentTarget.checked }, { onError: fail })}
        />
        <Group justify="space-between" mt="md">
          <Text size="sm" c="dimmed">
            Удалить группу можно, когда все её автоматизации выключены.
          </Text>
          <Button color="red" variant="light" onClick={() => setDeleting(true)}>
            Удалить группу…
          </Button>
        </Group>
      </Stack>
      <Modal opened={deleting} onClose={() => setDeleting(false)} title="Удалить группу?">
        <Stack>
          <Text size="sm">
            История запусков, версии, подключения группы, участники и приглашения удалятся без возврата. Схемы
            автоматизаций сохранятся в архиве у администратора.
          </Text>
          <TextInput
            label={`Введите название группы: ${group.name}`}
            value={typed}
            onChange={(e) => setTyped(e.currentTarget.value)}
            data-autofocus
          />
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setDeleting(false)}>
              Отмена
            </Button>
            <Button
              color="red"
              disabled={typed.trim() !== group.name}
              loading={del.isPending}
              onClick={() =>
                del.mutate(typed, {
                  onSuccess: () => {
                    setSpace(null);
                    notifications.show({ message: "Группа удалена" });
                    navigate("/automations");
                  },
                  onError: fail,
                })
              }
            >
              Удалить насовсем
            </Button>
          </Group>
        </Stack>
      </Modal>
    </Card>
  );
}

const ACTIONS: Record<string, string> = {
  "group.create": "создал(а) группу",
  "member.join": "вступил(а)",
  "member.role": "сменил(а) роль участника",
  "member.remove": "исключил(а) участника",
  "member.leave": "вышел(ла) из группы",
  "invite.create": "создал(а) приглашение",
  "invite.revoke": "отозвал(а) приглашение",
  "owner.offer": "предложил(а) владение",
  "owner.transfer": "принял(а) владение",
  "owner.appoint": "назначил(а) владельца",
  "credential.request": "попросил(а) подключение",
  "automation.publish": "опубликовал(а)",
  "automation.activate": "включил(а)",
  "automation.deactivate": "выключил(а)",
  "automation.delete": "удалил(а)",
  "automation.move": "перенёс(ла) в группу",
};

/** Журнал: вступления, роли, публикации, включения, удаления. Видят владелец и администратор. */
function Audit({ group, autoOpen = false }: { group: GroupDetail; autoOpen?: boolean }) {
  const adminMode = useAdminMode().on;
  const allowed = group.my_role === "owner" || adminMode;
  const [opened, setOpened] = useState(autoOpen);
  const audit = useGroupAudit(group.id, allowed && opened);
  if (!allowed) return null;
  return (
    <Card withBorder>
      <Group justify="space-between">
        <Title order={4}>Журнал</Title>
        {!opened && (
          <Button size="xs" variant="default" onClick={() => setOpened(true)}>
            Показать
          </Button>
        )}
      </Group>
      {opened && (
        <QueryState query={audit}>
          {(d) => (
            <Stack gap={4} mt="sm">
              {d.items.length === 0 && (
                <Text size="sm" c="dimmed">
                  Пока пусто
                </Text>
              )}
              {d.items.map((e) => (
                <Text key={e.id} size="sm">
                  <Text span c="dimmed" size="xs">
                    {formatDateTime(e.created_at)}
                  </Text>{" "}
                  <b>{e.actor_name || "—"}</b> {ACTIONS[e.action] ?? e.action}
                  {typeof e.details.name === "string" ? ` «${e.details.name}»` : ""}
                  {typeof e.details.version === "number" ? ` (v${e.details.version})` : ""}
                </Text>
              ))}
            </Stack>
          )}
        </QueryState>
      )}
    </Card>
  );
}
