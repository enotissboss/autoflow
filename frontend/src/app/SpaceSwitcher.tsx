import {
  ActionIcon,
  Badge,
  Button,
  Drawer,
  Group,
  Indicator,
  Menu,
  Modal,
  Stack,
  Switch,
  Text,
  Textarea,
  TextInput,
  Tooltip,
} from "@mantine/core";
import { useMediaQuery } from "@mantine/hooks";
import { useDisclosure } from "@mantine/hooks";
import { notifications } from "@mantine/notifications";
import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { userMessage } from "../api/errors";
import { useCreateGroup, useGroup, useGroups } from "../api/queries/groups";
import { useMe } from "../api/queries/auth";
import { QueryState } from "../components/QueryState";
import { GroupPanel } from "../pages/GroupPage";
import { useAdminMode, useSetAdminMode } from "./adminMode";
import { ROLE_LABEL } from "./roles";
import { setSpace, useSpace } from "./space";

export { ROLE_LABEL };

/** «Личное / <группа>» в шапке: в каком пространстве списки и новые автоматизации. */
export function SpaceSwitcher() {
  const space = useSpace();
  const groups = useGroups();
  const navigate = useNavigate();
  const [createOpened, createModal] = useDisclosure(false);
  const [panelOpened, panel] = useDisclosure(false);
  const adminMode = useAdminMode();
  const setAdminMode = useSetAdminMode();
  const me = useMe();
  const items = groups.data?.items ?? [];
  const current = items.find((g) => g.id === space);

  // Из группы вышли или её удалили — возвращаемся в «Личное».
  useEffect(() => {
    if (space && groups.data && !current) setSpace(null);
  }, [space, groups.data, current]);

  const choose = (id: string | null) => {
    setSpace(id);
    if (!/^\/(automations|executions|credentials)$/.test(window.location.pathname)) navigate("/automations");
  };

  return (
    <>
      <Menu position="bottom-start" withinPortal>
        <Menu.Target>
          <Button variant="default" size="xs" rightSection="▾" maw={220} aria-label="Пространство">
            <Text size="xs" truncate>
              {current ? current.name : "Личное"}
            </Text>
          </Button>
        </Menu.Target>
        <Menu.Dropdown miw={240}>
          <Menu.Label>Пространство</Menu.Label>
          <Menu.Item onClick={() => choose(null)} fw={space ? undefined : 600}>
            Личное
          </Menu.Item>
          {items.map((g) => (
            <Menu.Item
              key={g.id}
              onClick={() => choose(g.id)}
              fw={g.id === space ? 600 : undefined}
              rightSection={
                <Badge size="xs" variant="light" color={g.is_member === false ? "red" : "gray"}>
                  {g.is_member === false ? "админ" : ROLE_LABEL[g.my_role]}
                </Badge>
              }
            >
              {g.name}
            </Menu.Item>
          ))}
          <Menu.Divider />
          <Menu.Item onClick={createModal.open}>Создать группу…</Menu.Item>
          {adminMode.isAdmin && (
            <>
              <Menu.Divider />
              <Menu.Item
                closeMenuOnClick={false}
                onClick={() => setAdminMode.mutate(!adminMode.on)}
                rightSection={<Switch size="xs" checked={adminMode.on} readOnly aria-label="Режим администратора" />}
              >
                Режим администратора
              </Menu.Item>
            </>
          )}
        </Menu.Dropdown>
      </Menu>
      {current && (
        <Tooltip label={`Группа «${current.name}»: участники и настройки`} withArrow>
          <Indicator disabled={current.pending_owner_id !== me.data?.id} color="red" size={8} offset={4}>
            <ActionIcon variant="default" size="md" aria-label="Настройки группы" onClick={panel.open}>
              ⚙
            </ActionIcon>
          </Indicator>
        </Tooltip>
      )}
      {current && <GroupDrawer groupId={current.id} opened={panelOpened} onClose={panel.close} />}
      <CreateGroupModal
        opened={createOpened}
        onClose={createModal.close}
        onCreated={(id) => {
          setSpace(id);
          navigate(`/groups/${id}`);
        }}
      />
    </>
  );
}

function CreateGroupModal({
  opened,
  onClose,
  onCreated,
}: {
  opened: boolean;
  onClose: () => void;
  onCreated: (id: string) => void;
}) {
  const create = useCreateGroup();
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const submit = () => {
    if (!name.trim()) return;
    create.mutate(
      { name: name.trim(), description: description.trim() },
      {
        onSuccess: (g) => {
          const created = g as { id: string };
          setName("");
          setDescription("");
          onClose();
          onCreated(created.id);
        },
        onError: (e) => notifications.show({ color: "red", title: "Не получилось", message: userMessage(e) }),
      },
    );
  };
  return (
    <Modal opened={opened} onClose={onClose} title="Новая группа">
      <Stack>
        <Text size="sm" c="dimmed">
          Вы станете владельцем: пригласите людей ссылкой, подключения группы будут вашими.
        </Text>
        <TextInput
          label="Название"
          value={name}
          onChange={(e) => setName(e.currentTarget.value)}
          maxLength={100}
          required
          data-autofocus
        />
        <Textarea
          label="Описание"
          value={description}
          onChange={(e) => setDescription(e.currentTarget.value)}
          maxLength={500}
          autosize
          minRows={2}
        />
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>
            Отмена
          </Button>
          <Button onClick={submit} loading={create.isPending} disabled={!name.trim()}>
            Создать
          </Button>
        </Group>
      </Stack>
    </Modal>
  );
}

/** Группа в боковой панели справа (на телефоне — снизу на всю высоту). */
function GroupDrawer({ groupId, opened, onClose }: { groupId: string; opened: boolean; onClose: () => void }) {
  const isMobile = !!useMediaQuery("(max-width: 48em)");
  const group = useGroup(opened ? groupId : undefined);
  return (
    <Drawer
      opened={opened}
      onClose={onClose}
      position={isMobile ? "bottom" : "right"}
      size={isMobile ? "100%" : 480}
      title={group.data ? `${group.data.name} · ${ROLE_LABEL[group.data.my_role]}` : "Группа"}
    >
      <QueryState query={group}>{(g) => <GroupPanel group={g} />}</QueryState>
    </Drawer>
  );
}
