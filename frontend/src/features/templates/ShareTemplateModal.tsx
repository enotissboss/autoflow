import { Alert, Button, Group, Modal, Stack, Text, TextInput } from "@mantine/core";
import { CopyButton } from "../../components/CopyButton";
import { notifications } from "@mantine/notifications";
import { userMessage } from "../../api/errors";
import { useRevokeTemplate, useShareTemplate, useTemplateLink } from "../../api/queries/templates";
import { formatRelative } from "../../lib/format";

/**
 * «Поделиться шаблоном» (ТЗ «удобство», этап 6): ссылка на снимок черновика без подключений.
 * Получатель после входа создаёт копию у себя и выбирает свои подключения.
 */
export function ShareTemplateModal({
  automationId,
  opened,
  onClose,
}: {
  automationId: string;
  opened: boolean;
  onClose: () => void;
}) {
  const link = useTemplateLink(automationId, opened);
  const share = useShareTemplate(automationId);
  const revoke = useRevokeTemplate(automationId);
  const current = link.data ?? null;
  const url = current ? `${window.location.origin}${current.path}` : "";
  const onError = (e: unknown) =>
    notifications.show({ color: "red", title: "Не получилось", message: userMessage(e) });

  return (
    <Modal opened={opened} onClose={onClose} title="Поделиться шаблоном">
      <Stack>
        <Text size="sm">
          По ссылке откроется копия схемы <b>без подключений</b>: бот, таблицы и ключи ИИ получатель выберет
          свои.
        </Text>
        <Alert color="yellow" p="xs">
          <Text size="xs">
            В копию попадут настройки блоков — тексты, id чатов, ссылки на таблицы. Если там есть что-то
            личное, уберите перед тем как делиться.
          </Text>
        </Alert>
        {current ? (
          <>
            <Group gap="xs" wrap="nowrap" align="flex-end">
              <TextInput
                label="Ссылка"
                value={url}
                readOnly
                style={{ flex: 1 }}
                onFocus={(e) => e.currentTarget.select()}
              />
              <CopyButton value={url}>
                {({ copied, copy }) => (
                  <Button variant={copied ? "light" : "filled"} onClick={copy}>
                    {copied ? "Скопировано" : "Копировать"}
                  </Button>
                )}
              </CopyButton>
            </Group>
            <Text size="xs" c="dimmed">
              Снимок схемы — {formatRelative(current.updated_at)}. Копий по ссылке: {current.copies}.
            </Text>
            <Group justify="space-between">
              <Button
                variant="subtle"
                color="red"
                loading={revoke.isPending}
                onClick={() => revoke.mutate(undefined, { onError })}
              >
                Отключить ссылку
              </Button>
              <Button
                variant="default"
                loading={share.isPending}
                onClick={() => share.mutate(undefined, { onError })}
              >
                Обновить снимок
              </Button>
            </Group>
          </>
        ) : (
          <Group justify="flex-end">
            <Button
              loading={share.isPending || link.isPending}
              onClick={() => share.mutate(undefined, { onError })}
            >
              Создать ссылку
            </Button>
          </Group>
        )}
      </Stack>
    </Modal>
  );
}
