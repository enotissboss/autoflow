import { Alert, Group, Modal, SimpleGrid, Stack, Text, UnstyledButton } from "@mantine/core";
import { notifications } from "@mantine/notifications";
import { useMemo } from "react";
import { userMessage } from "../../api/errors";
import { useCreateFromTemplate } from "../../api/queries/automations";
import { useBlocks } from "../../api/queries/blocks";
import type { Automation } from "../../api/types";
import { Loader } from "../../components/Loader";
import { buildCatalog } from "../flow-editor/blockCatalog";
import { SCENARIOS } from "./scenarios";

type Props = { opened: boolean; onClose: () => void; onCreated: (a: Automation) => void };

/** «Создать из шаблона»: готовые схемы; остаётся выбрать бота и ключи. */
export function ScenarioModal({ opened, onClose, onCreated }: Props) {
  const blocks = useBlocks();
  const create = useCreateFromTemplate();
  const ready = useMemo(() => {
    if (!blocks.data) return [];
    const catalog = buildCatalog(blocks.data);
    return SCENARIOS.flatMap((s) => {
      const graph = s.build(catalog);
      return graph ? [{ scenario: s, graph }] : [];
    });
  }, [blocks.data]);

  const pick = (i: number) => {
    const { scenario, graph } = ready[i];
    create.mutate(
      { name: scenario.title, description: scenario.description, graph },
      {
        onSuccess: (a) => {
          onClose();
          onCreated(a);
          notifications.show({
            color: "green",
            title: "Схема собрана",
            message: `Осталось выбрать подключения: ${scenario.needs.join(", ")}. Блоки, где их не хватает, отмечены ⚠.`,
            autoClose: 8000,
          });
        },
      },
    );
  };

  return (
    <Modal opened={opened} onClose={onClose} title="Создать из шаблона" centered size="lg">
      {blocks.isPending ? (
        <Loader />
      ) : (
        <Stack gap="sm">
          <Text size="sm" c="dimmed">
            Схема создастся уже собранной — останется подключить бота и ключи. Всё можно поменять в редакторе.
          </Text>
          <SimpleGrid cols={{ base: 1, sm: 2 }} spacing="sm">
            {ready.map(({ scenario }, i) => (
              <UnstyledButton
                key={scenario.id}
                className="af-wizard-type"
                onClick={() => pick(i)}
                disabled={create.isPending}
                aria-label={scenario.title}
              >
                <Group gap="xs" wrap="nowrap" align="flex-start">
                  <Text fz={24} lh={1}>
                    {scenario.icon}
                  </Text>
                  <Stack gap={2}>
                    <Text fw={600} size="sm">
                      {scenario.title}
                    </Text>
                    <Text size="xs" c="dimmed">
                      {scenario.description}
                    </Text>
                    <Text size="xs" c="dimmed">
                      Понадобится: {scenario.needs.join(", ")}
                    </Text>
                  </Stack>
                </Group>
              </UnstyledButton>
            ))}
          </SimpleGrid>
          {create.isPending && <Loader />}
          {create.error && (
            <Alert color="red" role="alert">
              {userMessage(create.error)}
            </Alert>
          )}
        </Stack>
      )}
    </Modal>
  );
}
