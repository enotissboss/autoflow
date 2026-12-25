import { ActionIcon, Alert, Button, Group, Stack, Table, Text } from "@mantine/core";
import { useMediaQuery } from "@mantine/hooks";
import { notifications } from "@mantine/notifications";
import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useCurrentGroup } from "../api/queries/groups";
import { setSpace } from "../app/space";
import { AskOwnerButton } from "../features/credentials/AskOwnerButton";
import { TransferCredentialModal } from "../features/credentials/TransferCredentialModal";
import { isApiError, userMessage } from "../api/errors";
import { useRefreshAiSpending } from "../api/queries/ai";
import {
  useCredentialInfo,
  useCredentials,
  useCredentialTypes,
  useDeleteCredential,
} from "../api/queries/credentials";
import type { Credential, CredentialType } from "../api/types";
import { confirmAction } from "../components/ConfirmDialog";
import { EmptyState } from "../components/EmptyState";
import { ErrorState } from "../components/ErrorState";
import { Icon } from "../components/Icon";
import { Loader } from "../components/Loader";
import { PageHeader } from "../components/PageHeader";
import { CredentialDetails } from "../features/credentials/CredentialDetails";
import { CredentialWizardModal } from "../features/credentials/CredentialWizardModal";
import { formatDateTime } from "../lib/format";

/** Тип подключения с ключом OpenRouter: его сведения — ещё и расходы на ИИ. */
const OPENROUTER = "openrouter";

export function CredentialsPage() {
  const isMobile = !!useMediaQuery("(max-width: 48em)");
  const types = useCredentialTypes();
  const creds = useCredentials();
  const group = useCurrentGroup();
  // В группе подключения добавляет и удаляет только её владелец (секреты — его).
  const owner = !group || group.my_role === "owner";
  // ?new=<type> — открыть мастер сразу (ссылки из подсказок и онбординга).
  const [sp, setSp] = useSearchParams();
  const newType = sp.get("new");
  const [opened, setOpened] = useState(newType !== null);
  // ?group=<id> — ссылка из просьбы участника: открыть в пространстве этой группы.
  const linkGroup = sp.get("group");
  useEffect(() => {
    if (linkGroup) setSpace(linkGroup);
  }, [linkGroup]);

  const close = () => {
    setOpened(false);
    if (newType !== null) setSp({}, { replace: true });
  };

  const addButton = owner ? (
    <Button onClick={() => setOpened(true)} disabled={!types.data?.length}>
      Добавить подключение
    </Button>
  ) : (
    <AskOwnerButton groupId={group!.id} />
  );

  const loading = types.isPending || creds.isPending;
  const error = types.error ?? creds.error;

  return (
    <>
      <PageHeader title={group ? `Подключения группы «${group.name}»` : "Подключения"} actions={addButton} />
      {group && (
        <Text size="sm" c="dimmed" mb="md">
          Секреты подключений группы у владельца ({group.owner_name}). Участники выбирают их в блоках,
          значения не видит никто.
        </Text>
      )}
      {loading ? (
        <Loader />
      ) : error ? (
        <ErrorState
          error={error}
          onRetry={() => {
            types.refetch();
            creds.refetch();
          }}
        />
      ) : creds.data!.length === 0 ? (
        <EmptyState
          title="Подключений пока нет"
          description="Подключение — это доступ к внешнему сервису: токен Telegram-бота, ключ Google и т. п. Блоки автоматизаций используют их."
          action={addButton}
        />
      ) : (
        <Table.ScrollContainer minWidth={isMobile ? 0 : 640}>
          <Table highlightOnHover className="af-cards">
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Название</Table.Th>
                <Table.Th>Тип</Table.Th>
                <Table.Th>Секрет</Table.Th>
                <Table.Th>Используется</Table.Th>
                <Table.Th>Изменено</Table.Th>
                <Table.Th />
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {creds.data!.map((c) => (
                <CredentialRow key={c.id} c={c} types={types.data!} owner={owner} />
              ))}
            </Table.Tbody>
          </Table>
        </Table.ScrollContainer>
      )}
      <CredentialWizardModal
        opened={opened && owner}
        onClose={close}
        type={newType || null}
        onCreated={(c) =>
          notifications.show({ color: "green", message: `Подключение «${c.name}» сохранено` })
        }
      />
    </>
  );
}

function CredentialRow({ c, types, owner }: { c: Credential; types: CredentialType[]; owner: boolean }) {
  const del = useDeleteCredential();
  const [open, setOpen] = useState(false);
  const [transferOpened, setTransferOpened] = useState(false);
  // Сведения (живая проверка) — только у развёрнутой строки.
  const check = useCredentialInfo(c.id, open);
  const refreshAi = useRefreshAiSpending(c.id);
  const qc = useQueryClient();
  const [conflict, setConflict] = useState<string | null>(null);
  const typeTitle = types.find((t) => t.type === c.type)?.title ?? c.type;

  // «Проверить»: раскрыть строку (сведения загрузятся) или обновить уже открытые.
  const onCheck = () => {
    if (!open) {
      qc.invalidateQueries({ queryKey: ["credential-info", c.id] });
      return setOpen(true);
    }
    check.refetch();
    if (c.type === OPENROUTER && owner)
      refreshAi.mutate(undefined, {
        onError: (e) => notifications.show({ color: "red", message: userMessage(e) }),
      });
  };

  const onDelete = async () => {
    const ok = await confirmAction({
      title: "Удалить подключение?",
      message:
        c.used_in_automations > 0
          ? `«${c.name}» используется в автоматизациях: ${c.used_in_automations}. Подключение будет убрано из блоков, затронутые автоматизации будут выключены. Для запуска выберите другое подключение и опубликуйте схему.`
          : `«${c.name}» будет удалено.`,
      confirmLabel: "Удалить",
    });
    if (!ok) return;
    setConflict(null);
    del.mutate(c.id, {
      onSuccess: () => notifications.show({ message: "Подключение удалено" }),
      onError: (e) => {
        if (isApiError(e) && e.status === 409) setConflict(e.message);
        else notifications.show({ color: "red", message: userMessage(e) });
      },
    });
  };

  return (
    <>
      <Table.Tr className="af-cred-row" data-open={open || undefined}>
        <Table.Td data-primary fw={500}>
          <Group gap={6} wrap="nowrap">
            <ActionIcon
              variant="subtle"
              size="sm"
              onClick={() => setOpen((o) => !o)}
              aria-expanded={open}
              aria-label={open ? "Свернуть сведения" : "Показать сведения"}
            >
              <Icon
                name="chevron"
                size={16}
                style={{ transform: open ? "rotate(90deg)" : undefined, transition: "transform 150ms ease" }}
              />
            </ActionIcon>
            <Text fw={500} truncate>
              {c.name}
            </Text>
          </Group>
        </Table.Td>
        <Table.Td data-label="Тип">{typeTitle}</Table.Td>
        <Table.Td data-label="Секрет">
          <Text size="sm" c="dimmed">
            ••••••••
          </Text>
        </Table.Td>
        <Table.Td data-label="Используется">
          {c.used_in_automations > 0 ? `в ${c.used_in_automations} автом.` : "нигде"}
        </Table.Td>
        <Table.Td data-label="Изменено">{formatDateTime(c.updated_at)}</Table.Td>
        <Table.Td data-actions>
          <Group gap="xs" justify="flex-end" wrap="nowrap">
            <Button
              size="xs"
              variant="default"
              onClick={onCheck}
              loading={check.isFetching || refreshAi.isPending}
            >
              {owner ? "Проверить" : "Сведения"}
            </Button>
            {owner && (
              <Button size="xs" variant="default" onClick={() => setTransferOpened(true)}>
                Передать…
              </Button>
            )}
            {owner && (
              <Button size="xs" color="red" variant="light" onClick={onDelete} loading={del.isPending}>
                Удалить
              </Button>
            )}
            {transferOpened && (
              <TransferCredentialModal
                credential={c}
                opened={transferOpened}
                onClose={() => setTransferOpened(false)}
              />
            )}
          </Group>
        </Table.Td>
      </Table.Tr>
      {open && (
        <Table.Tr className="af-cred-details">
          <Table.Td colSpan={6}>
            <CredentialDetails c={c} check={check} owner={owner} />
          </Table.Td>
        </Table.Tr>
      )}
      {conflict && (
        <Table.Tr>
          <Table.Td colSpan={6}>
            <Alert color="orange" p="xs" withCloseButton onClose={() => setConflict(null)}>
              <Stack gap={2}>
                <Text size="sm">{conflict}</Text>
                <Text size="xs">Не удалось удалить подключение. Обновите страницу и повторите попытку.</Text>
              </Stack>
            </Alert>
          </Table.Td>
        </Table.Tr>
      )}
    </>
  );
}
