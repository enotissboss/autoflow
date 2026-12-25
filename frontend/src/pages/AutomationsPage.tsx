import {
  ActionIcon,
  Anchor,
  Avatar,
  Tooltip,
  Button,
  Group,
  Menu,
  Pagination,
  Select,
  Stack,
  Switch,
  Table,
  Text,
  TextInput,
} from "@mantine/core";
import { useDisclosure, useMediaQuery } from "@mantine/hooks";
import { notifications } from "@mantine/notifications";
import { useEffect, useState } from "react";
import { useCurrentGroup } from "../api/queries/groups";
import { MoveToGroupModal } from "./MoveToGroupModal";
import { ShareTemplateModal } from "../features/templates/ShareTemplateModal";
import { useAdminMode } from "../app/adminMode";
import { useSpace } from "../app/space";
import { Link, useNavigate } from "react-router-dom";
import { userMessage } from "../api/errors";
import { useMe } from "../api/queries/auth";
import { UserAvatar } from "../components/UserAvatar";
import {
  useAutomations,
  useDeleteAutomation,
  useSetAutomationActive,
  useCopyAutomation,
} from "../api/queries/automations";
import type { AutomationStatus, AutomationSummary } from "../api/types";
import { confirmAction } from "../components/ConfirmDialog";
import { EmptyState } from "../components/EmptyState";
import { PageHeader } from "../components/PageHeader";
import { QueryState } from "../components/QueryState";
import { StatusBadge } from "../components/StatusBadge";
import { formatDateTime, formatRelative, pageToOffset, totalPages } from "../lib/format";
import { useDebounced } from "../lib/useDebounced";
import { OnboardingChecklist } from "../features/onboarding/OnboardingChecklist";
import { DashboardPanel } from "../features/dashboard/DashboardPanel";
import { AutomationInfoModal } from "./AutomationInfoModal";
import { CreateAutomationModal } from "./CreateAutomationModal";
import { ScenarioModal } from "../features/scenarios/ScenarioModal";

const LIMIT = 20;

export function AutomationsPage() {
  const navigate = useNavigate();
  const isMobile = !!useMediaQuery("(max-width: 48em)");
  const [createOpened, createModal] = useDisclosure();
  const [templateOpened, templateModal] = useDisclosure();
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState<AutomationStatus | null>(null);
  const [page, setPage] = useState(1);
  const q = useDebounced(search.trim());
  const group = useCurrentGroup();
  const space = useSpace();
  useEffect(() => setPage(1), [space]);
  const canCreate = !group || group.my_role !== "viewer";
  // ТЗ «удобство», п. 2: в режиме админа «Личное» — все автоматизации сервиса, фильтр «Владелец».
  const adminAll = useAdminMode().on && !space;
  const [ownerKind, setOwnerKind] = useState<"person" | "group" | null>(null);
  const list = useAutomations({
    search: q || undefined,
    status: status ?? undefined,
    owner_kind: adminAll ? (ownerKind ?? undefined) : undefined,
    limit: LIMIT,
    offset: pageToOffset(page, LIMIT),
  });
  const filtered = !!q || !!status;

  const createButton = !canCreate ? undefined : (
    <Group gap="xs">
      <Button variant="light" onClick={templateModal.open}>
        Создать из шаблона
      </Button>
      <Button onClick={createModal.open}>Создать</Button>
    </Group>
  );

  return (
    <>
      <PageHeader
        title={
          group
            ? `Автоматизации группы «${group.name}»`
            : adminAll
              ? "Все автоматизации сервиса"
              : "Автоматизации"
        }
        actions={createButton}
      />
      <OnboardingChecklist onCreate={createModal.open} />
      <DashboardPanel />
      <Group mb="md" align="flex-end">
        <TextInput
          placeholder="Поиск по названию"
          value={search}
          onChange={(e) => {
            setSearch(e.currentTarget.value);
            setPage(1);
          }}
          w={280}
        />
        <Select
          placeholder="Любой статус"
          clearable
          data={[
            { value: "active", label: "Включена" },
            { value: "inactive", label: "Выключена" },
          ]}
          value={status}
          onChange={(v) => {
            setStatus(v as AutomationStatus | null);
            setPage(1);
          }}
          w={180}
          aria-label="Статус"
        />
        {adminAll && (
          <Select
            placeholder="Владелец: все"
            clearable
            data={[
              { value: "person", label: "Личные людей" },
              { value: "group", label: "Групповые" },
            ]}
            value={ownerKind}
            onChange={(v) => {
              setOwnerKind(v as "person" | "group" | null);
              setPage(1);
            }}
            w={180}
            aria-label="Владелец автоматизаций"
          />
        )}
      </Group>
      <QueryState
        query={list}
        isEmpty={(d) => d.items.length === 0}
        empty={
          filtered ? (
            <EmptyState title="Ничего не нашли" description="Измените поиск или фильтр." />
          ) : (
            <EmptyState
              title="Автоматизаций пока нет"
              description="Начните с готового шаблона или соберите схему из блоков сами."
              action={createButton}
            />
          )
        }
      >
        {(d) => (
          <Stack>
            <Table.ScrollContainer minWidth={isMobile ? 0 : 680}>
              <Table highlightOnHover className="af-cards">
                <Table.Thead>
                  <Table.Tr>
                    <Table.Th>Название</Table.Th>
                    <Table.Th>Владелец</Table.Th>
                    <Table.Th>Изменена</Table.Th>
                    <Table.Th>Статус</Table.Th>
                    <Table.Th />
                  </Table.Tr>
                </Table.Thead>
                <Table.Tbody>
                  {d.items.map((a) => (
                    <AutomationRow key={a.id} a={a} />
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
      <CreateAutomationModal
        opened={createOpened}
        onClose={createModal.close}
        onCreated={(a) => navigate(`/automations/${a.id}`)}
      />
      <ScenarioModal
        opened={templateOpened}
        onClose={templateModal.close}
        onCreated={(a) => navigate(`/automations/${a.id}`)}
      />
    </>
  );
}

function AutomationRow({ a }: { a: AutomationSummary }) {
  const setActive = useSetAutomationActive();
  const del = useDeleteAutomation();
  const [infoOpened, info] = useDisclosure(false);
  const canEdit = a.my_role !== "viewer";
  const canDelete = a.my_role === "owner";
  const [moveOpened, move] = useDisclosure(false);
  const [shareOpened, shareModal] = useDisclosure(false);
  const copy = useCopyAutomation();
  const me = useMe().data;
  // Своя личная — фото из Telegram; группа — значок; чужая (режим админа) — инициалы.
  const mine = !a.group_id && !!me && a.owner_id === me.id;
  const copyToPersonal = () =>
    copy.mutate(a.id, {
      onSuccess: () =>
        notifications.show({ message: "Копия появилась в «Личном» — без подключений и истории" }),
      onError: (e) => notifications.show({ color: "red", title: "Не получилось", message: userMessage(e) }),
    });

  const toggle = async () => {
    const active = a.status !== "active";
    if (!active) {
      const ok = await confirmAction({
        title: "Выключить автоматизацию?",
        message: `«${a.name}» перестанет реагировать на события.`,
        confirmLabel: "Выключить",
      });
      if (!ok) return;
    }
    setActive.mutate(
      { id: a.id, active },
      {
        onError: (e) => notifications.show({ color: "red", title: "Не получилось", message: userMessage(e) }),
      },
    );
  };

  const remove = async () => {
    const ok = await confirmAction({
      title: "Удалить автоматизацию?",
      message: `«${a.name}» будет удалена. История запусков и версии удалятся без возврата.`,
      confirmLabel: "Удалить",
    });
    if (!ok) return;
    del.mutate(a.id, {
      onSuccess: () => notifications.show({ message: "Автоматизация удалена" }),
      onError: (e) =>
        notifications.show({ color: "red", title: "Не удалось удалить", message: userMessage(e) }),
    });
  };

  return (
    <Table.Tr>
      <Table.Td data-primary>
        <Anchor component={Link} to={`/automations/${a.id}`} fw={500}>
          {a.name}
        </Anchor>
        {a.description && (
          <Text size="xs" c="dimmed" lineClamp={1}>
            {a.description}
          </Text>
        )}
      </Table.Td>
      <Table.Td data-label="Владелец">
        <Group gap={8} wrap="nowrap">
          {mine && me ? (
            <UserAvatar user={me} size={24} />
          ) : (
            <Avatar size={24} radius="xl" color="initials" name={a.group_name ?? a.owner_name}>
              {a.group_id ? "👥" : undefined}
            </Avatar>
          )}
          <Text size="sm" truncate maw={180}>
            {a.group_name ?? a.owner_name}
          </Text>
        </Group>
      </Table.Td>
      <Table.Td data-label="Изменена">
        <Tooltip label={formatDateTime(a.updated_at)} withArrow>
          <Text size="sm" span>
            {a.updated_by_name ? `${a.updated_by_name} · ` : ""}
            {formatRelative(a.updated_at)}
          </Text>
        </Tooltip>
      </Table.Td>
      <Table.Td data-label="Статус">
        <Group gap={6} wrap="nowrap">
          {canEdit ? (
            <Switch
              checked={a.status === "active"}
              onChange={toggle}
              disabled={setActive.isPending || (!a.latest_version && a.status !== "active")}
              aria-label={a.status === "active" ? "Выключить" : "Включить"}
              title={!a.latest_version ? "Сначала опубликуйте схему" : undefined}
            />
          ) : (
            <StatusBadge status={a.status} />
          )}
          {a.status === "active" && a.trigger_error && (
            <Tooltip label={`Триггер не работает: ${a.trigger_error}`} multiline w={260} withArrow>
              <span
                aria-label="Триггер не работает"
                style={{
                  width: 8,
                  height: 8,
                  borderRadius: 999,
                  background: "var(--mantine-color-orange-6)",
                }}
              />
            </Tooltip>
          )}
        </Group>
      </Table.Td>
      <Table.Td data-actions>
        <Menu position="bottom-end" withinPortal>
          <Menu.Target>
            <ActionIcon variant="subtle" aria-label="Действия" loading={setActive.isPending || del.isPending}>
              ⋯
            </ActionIcon>
          </Menu.Target>
          <Menu.Dropdown>
            <Menu.Item component={Link} to={`/automations/${a.id}`}>
              Открыть редактор
            </Menu.Item>
            {canEdit && <Menu.Item onClick={info.open}>Название и описание…</Menu.Item>}
            <Menu.Item component={Link} to={`/executions?automation_id=${a.id}`}>
              История запусков
            </Menu.Item>
            {!a.group_id && canDelete && <Menu.Item onClick={move.open}>Перенести в группу…</Menu.Item>}
            {a.group_id && <Menu.Item onClick={copyToPersonal}>Копия в личное</Menu.Item>}
            {canEdit && <Menu.Item onClick={shareModal.open}>Поделиться шаблоном…</Menu.Item>}
            {canDelete && (
              <>
                <Menu.Divider />
                <Menu.Item color="red" onClick={remove}>
                  Удалить
                </Menu.Item>
              </>
            )}
          </Menu.Dropdown>
        </Menu>
        <AutomationInfoModal automation={a} opened={infoOpened} onClose={info.close} />
        {!a.group_id && <MoveToGroupModal automation={a} opened={moveOpened} onClose={move.close} />}
        {shareOpened && <ShareTemplateModal automationId={a.id} opened onClose={shareModal.close} />}
      </Table.Td>
    </Table.Tr>
  );
}
