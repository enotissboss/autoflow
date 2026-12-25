import { Button, Group, Modal, Select, Stack, Text, Textarea } from "@mantine/core";
import { useDisclosure } from "@mantine/hooks";
import { notifications } from "@mantine/notifications";
import { useEffect, useState } from "react";
import { userMessage } from "../../api/errors";
import { useCredentialTypes } from "../../api/queries/credentials";
import { useRequestCredential } from "../../api/queries/groups";

/**
 * «Попросить владельца»: в группе подключения добавляет только владелец (секреты — его).
 * Участнику вместо мастера — просьба: владельцу придёт сообщение в Telegram со ссылкой на мастер.
 */
export function AskOwnerModal({
  groupId,
  opened,
  onClose,
  type,
}: {
  groupId: string;
  opened: boolean;
  onClose: () => void;
  /** Тип уже известен (подсказка «Не выбран бот» в блоке). */
  type?: string | null;
}) {
  const types = useCredentialTypes();
  const ask = useRequestCredential(groupId);
  const [chosen, setChosen] = useState<string | null>(type ?? null);
  const [comment, setComment] = useState("");
  useEffect(() => {
    if (opened) setChosen(type ?? types.data?.[0]?.type ?? null);
  }, [opened, type, types.data]);

  const send = () =>
    chosen &&
    ask.mutate(
      { type: chosen, comment: comment.trim() },
      {
        onSuccess: () => {
          notifications.show({ message: "Владелец группы получит просьбу в Telegram" });
          setComment("");
          onClose();
        },
        onError: (e) => notifications.show({ color: "red", title: "Не получилось", message: userMessage(e) }),
      },
    );

  return (
    <Modal opened={opened} onClose={onClose} title="Попросить владельца группы">
      <Stack>
        <Text size="sm" c="dimmed">
          Подключения группы добавляет её владелец: секреты остаются у него. Он получит сообщение со ссылкой.
        </Text>
        <Select
          label="Какое подключение"
          data={(types.data ?? []).map((t) => ({ value: t.type, label: t.title }))}
          value={chosen}
          onChange={setChosen}
          allowDeselect={false}
        />
        <Textarea
          label="Комментарий"
          placeholder="Например: бот для чата продаж"
          value={comment}
          maxLength={300}
          onChange={(e) => setComment(e.currentTarget.value)}
        />
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>
            Отмена
          </Button>
          <Button onClick={send} loading={ask.isPending} disabled={!chosen}>
            Отправить
          </Button>
        </Group>
      </Stack>
    </Modal>
  );
}

export function AskOwnerButton({ groupId }: { groupId: string }) {
  const [opened, modal] = useDisclosure(false);
  return (
    <>
      <Button variant="light" onClick={modal.open}>
        Попросить владельца
      </Button>
      <AskOwnerModal groupId={groupId} opened={opened} onClose={modal.close} />
    </>
  );
}
