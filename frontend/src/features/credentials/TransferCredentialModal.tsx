import { Alert, Button, Checkbox, Group, Modal, SegmentedControl, Select, Stack, Text, TextInput } from "@mantine/core";
import { notifications } from "@mantine/notifications";
import { useState } from "react";
import { userMessage } from "../../api/errors";
import { useCredentialUsages, useTransferCredential } from "../../api/queries/credentials";
import { useGroups } from "../../api/queries/groups";
import type { Credential } from "../../api/types";

/**
 * «Передать…» (ТЗ «удобство», п. 4): подарок группе или человеку — получатель ничего не подтверждает,
 * вернуть ключ может только он сам. Включённые автоматизации с ключом мешают передаче; выключенные
 * личные можно перенести в группу вместе с ним.
 */
export function TransferCredentialModal({
  credential,
  opened,
  onClose,
}: {
  credential: Credential;
  opened: boolean;
  onClose: () => void;
}) {
  const [to, setTo] = useState<"group" | "person">("group");
  const [groupId, setGroupId] = useState<string | null>(null);
  const [username, setUsername] = useState("");
  const [moving, setMoving] = useState<string[]>([]);
  const groups = useGroups({ enabled: opened });
  const usages = useCredentialUsages(credential.id, opened);
  const transfer = useTransferCredential();
  const targets = (groups.data?.items ?? []).filter(
    (g) => g.is_member !== false && g.my_role !== "viewer" && g.id !== credential.group_id,
  );
  const active = (usages.data ?? []).filter((u) => u.status === "active");
  const idle = (usages.data ?? []).filter((u) => u.status !== "active");
  // Вместе с ключом в группу переезжают только личные выключенные автоматизации.
  const canMove = to === "group" && !credential.group_id;
  const blocked = active.length > 0;
  const ready = to === "group" ? !!groupId : !!username.trim();

  const submit = () =>
    transfer.mutate(
      {
        id: credential.id,
        group_id: to === "group" ? groupId : null,
        username: to === "person" ? username.trim().replace(/^@/, "") : null,
        automation_ids: canMove ? moving : [],
      },
      {
        onSuccess: () => {
          notifications.show({ message: `Подключение «${credential.name}» передано` });
          onClose();
        },
        onError: (e) => notifications.show({ color: "red", title: "Не получилось", message: userMessage(e) }),
      },
    );

  return (
    <Modal opened={opened} onClose={onClose} title={`Передать «${credential.name}»`}>
      <Stack>
        <SegmentedControl
          value={to}
          onChange={(v) => setTo(v as "group" | "person")}
          data={[
            { value: "group", label: "В группу" },
            { value: "person", label: "Человеку" },
          ]}
        />
        {to === "group" ? (
          <Select
            label="Группа"
            placeholder={targets.length ? "Выберите группу" : "Нет групп, где вы владелец или редактор"}
            data={targets.map((g) => ({ value: g.id, label: g.name }))}
            value={groupId}
            onChange={setGroupId}
          />
        ) : (
          <TextInput
            label="Кому"
            placeholder="@username"
            value={username}
            onChange={(e) => setUsername(e.currentTarget.value)}
          />
        )}
        {blocked && (
          <Alert color="orange" title="Сначала выключите">
            {active.map((u) => `«${u.name}»`).join(", ")} — эти автоматизации работают на этом ключе.
          </Alert>
        )}
        {idle.length > 0 && (
          <Stack gap={6}>
            <Text size="sm" fw={500}>
              Используют ключ (выключены):
            </Text>
            {idle.map((u) =>
              canMove ? (
                <Checkbox
                  key={u.automation_id}
                  label={`«${u.name}» — перенести в группу вместе с ключом`}
                  checked={moving.includes(u.automation_id)}
                  onChange={(e) =>
                    setMoving((m) =>
                      e.currentTarget.checked ? [...m, u.automation_id] : m.filter((x) => x !== u.automation_id),
                    )
                  }
                />
              ) : (
                <Text key={u.automation_id} size="sm" c="dimmed">
                  «{u.name}» — останется без ключа: в блоке будет «Подключение не найдено»
                </Text>
              ),
            )}
          </Stack>
        )}
        <Text size="xs" c="dimmed">
          Ключ перейдёт сразу и без возврата: получатель ничего не подтверждает. Секрет не показывается никому.
        </Text>
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>
            Отмена
          </Button>
          <Button onClick={submit} loading={transfer.isPending} disabled={!ready || blocked}>
            Передать
          </Button>
        </Group>
      </Stack>
    </Modal>
  );
}
