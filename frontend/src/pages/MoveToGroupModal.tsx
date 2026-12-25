import { Alert, Button, Group, Modal, Select, Stack, Text } from "@mantine/core";
import { useQuery } from "@tanstack/react-query";
import { notifications } from "@mantine/notifications";
import { useMemo, useState } from "react";
import { api, unwrap } from "../api/client";
import { userMessage } from "../api/errors";
import { useAutomation, useMoveAutomation } from "../api/queries/automations";
import { useCredentials, useCredentialTypes } from "../api/queries/credentials";
import { useGroups } from "../api/queries/groups";
import type { AutomationSummary } from "../api/types";
import { setSpace } from "../app/space";

/**
 * «Перенести в группу»: только выключенную. Каждое личное подключение схемы заменяется
 * подключением группы того же типа; без замены блок покажет «Не выбран бот».
 */
export function MoveToGroupModal({
  automation,
  opened,
  onClose,
}: {
  automation: AutomationSummary;
  opened: boolean;
  onClose: () => void;
}) {
  const groups = useGroups({ enabled: opened });
  const full = useAutomation(opened ? automation.id : undefined);
  const personal = useCredentials();
  const types = useCredentialTypes();
  const move = useMoveAutomation();
  const [groupId, setGroupId] = useState<string | null>(null);
  const [mapping, setMapping] = useState<Record<string, string | null>>({});
  const targets = (groups.data?.items ?? []).filter((g) => g.my_role !== "viewer");
  const groupCreds = useQuery({
    queryKey: ["credentials", { group_id: groupId }],
    queryFn: () => unwrap(api.GET("/api/v1/credentials", { params: { query: { group_id: groupId! } } })),
    enabled: !!groupId,
  });

  // Личные подключения, которые стоят в блоках черновика.
  const used = useMemo(() => {
    const ids = new Set<string>();
    for (const n of full.data?.draft.graph.nodes ?? [])
      for (const v of Object.values(n.settings ?? {})) if (typeof v === "string") ids.add(v);
    return (personal.data ?? []).filter((c) => ids.has(c.id));
  }, [full.data, personal.data]);
  const titleOf = (t: string) => types.data?.find((x) => x.type === t)?.title ?? t;

  const submit = () =>
    groupId &&
    move.mutate(
      { id: automation.id, group_id: groupId, credentials: mapping },
      {
        onSuccess: () => {
          notifications.show({ message: "Автоматизация перенесена в группу" });
          setSpace(groupId);
          onClose();
        },
        onError: (e) => notifications.show({ color: "red", title: "Не получилось", message: userMessage(e) }),
      },
    );

  return (
    <Modal opened={opened} onClose={onClose} title={`Перенести «${automation.name}» в группу`}>
      <Stack>
        {automation.status === "active" ? (
          <Alert color="orange">Сначала выключите автоматизацию.</Alert>
        ) : targets.length === 0 ? (
          <Alert color="gray">Нет групп, где вы владелец или редактор.</Alert>
        ) : (
          <>
            <Text size="sm" c="dimmed">
              История запусков и версии переедут вместе с ней. Личные подключения в группе не работают — выберите
              замену из подключений группы.
            </Text>
            <Select
              label="Группа"
              data={targets.map((g) => ({ value: g.id, label: g.name }))}
              value={groupId}
              onChange={(v) => {
                setGroupId(v);
                setMapping({});
              }}
            />
            {groupId &&
              used.map((c) => (
                <Select
                  key={c.id}
                  label={`Вместо «${c.name}» (${titleOf(c.type)})`}
                  placeholder="Не выбрано — блок покажет «Не выбран бот»"
                  data={(groupCreds.data ?? []).filter((g) => g.type === c.type).map((g) => ({ value: g.id, label: g.name }))}
                  value={mapping[c.id] ?? null}
                  onChange={(v) => setMapping((m) => ({ ...m, [c.id]: v }))}
                  clearable
                />
              ))}
          </>
        )}
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>
            Отмена
          </Button>
          <Button onClick={submit} loading={move.isPending} disabled={!groupId || automation.status === "active"}>
            Перенести
          </Button>
        </Group>
      </Stack>
    </Modal>
  );
}
