import { Alert, Button, Group, Modal, SegmentedControl, Select, Stack, Text, Textarea } from "@mantine/core";
import { useState } from "react";
import { fieldErrors, userMessage } from "../../api/errors";
import type { BlockDefinition } from "../../api/types";
import { sampleFromSchema } from "./sample";

/** Триггер схемы: узел, его блок и подпись для выбора. */
export type TestTrigger = { nodeId: string; def: BlockDefinition; label: string };

type Props = {
  opened: boolean;
  /** Триггеры схемы; с нескольких — выбор, с какого запустить. */
  triggers: TestTrigger[];
  loading: boolean;
  error: unknown;
  onClose: () => void;
  onRun: (payload: Record<string, unknown>, triggerNodeId: string | null) => void;
};

const sample = (t: TestTrigger | undefined) =>
  JSON.stringify(sampleFromSchema(t?.def.output_schema) ?? {}, null, 2);

/** Тестовый запуск: JSON trigger_payload, предзаполненный по output_schema выбранного триггера. */
export function TestRunModal({ opened, triggers, loading, error, onClose, onRun }: Props) {
  const [text, setText] = useState("");
  const [picked, setPicked] = useState<string | null>(null);
  const [parseError, setParseError] = useState<string | null>(null);
  const serverField = fieldErrors(error, ["body"]);
  const trigger = triggers.find((t) => t.nodeId === picked) ?? triggers[0];

  const reset = (t = trigger) => setText(sample(t));
  const choose = (nodeId: string | null) => {
    setPicked(nodeId);
    reset(triggers.find((t) => t.nodeId === nodeId));
  };

  const submit = () => {
    try {
      const v = JSON.parse(text);
      if (!v || typeof v !== "object" || Array.isArray(v)) throw new Error();
      setParseError(null);
      onRun(v, triggers.length > 1 && trigger ? trigger.nodeId : null);
    } catch {
      setParseError("Нужен JSON-объект");
    }
  };

  const options = triggers.map((t) => ({ value: t.nodeId, label: t.label }));
  return (
    <Modal
      opened={opened}
      onClose={onClose}
      title="Тестовый запуск"
      size="lg"
      centered
      onEnterTransitionEnd={() => !text && reset()}
    >
      <Stack>
        {triggers.length > 1 &&
          (triggers.length <= 3 ? (
            <SegmentedControl
              value={trigger?.nodeId}
              onChange={choose}
              data={options}
              fullWidth
              aria-label="С какого триггера запустить"
            />
          ) : (
            <Select
              label="С какого триггера запустить"
              data={options}
              value={trigger?.nodeId ?? null}
              onChange={choose}
            />
          ))}
        <Text size="sm" c="dimmed">
          {trigger
            ? `Данные, которые как будто пришли от триггера «${trigger.label}». Запускается текущий черновик${
                triggers.length > 1 ? "; ветки других триггеров пропускаются" : ""
              }.`
            : "В схеме нет триггера."}
        </Text>
        <Textarea
          value={text}
          onChange={(e) => setText(e.currentTarget.value)}
          autosize
          minRows={10}
          maxRows={20}
          styles={{ input: { fontFamily: "monospace", fontSize: 12 } }}
          error={parseError ?? serverField.trigger_payload}
          aria-label="trigger_payload"
        />
        {error != null && !serverField.trigger_payload && (
          <Alert color="red" role="alert">
            {userMessage(error)}
          </Alert>
        )}
        <Group justify="space-between">
          <Button variant="subtle" onClick={() => reset()}>
            Заполнить заново
          </Button>
          <Group>
            <Button variant="default" onClick={onClose}>
              Отмена
            </Button>
            <Button onClick={submit} loading={loading} disabled={!trigger}>
              Запустить
            </Button>
          </Group>
        </Group>
      </Stack>
    </Modal>
  );
}
