import { Alert, Button, Group, Modal, Stack, TextInput, Textarea } from "@mantine/core";
import { useEffect, useState } from "react";
import { fieldErrors, isApiError, unmatchedErrors, userMessage } from "../api/errors";
import { useUpdateAutomation } from "../api/queries/automations";
import type { AutomationSummary } from "../api/types";

export const DESCRIPTION_MAX = 500;

type Props = {
  automation: Pick<AutomationSummary, "id" | "name" | "description">;
  opened: boolean;
  onClose: () => void;
};

/** Название и описание автоматизации: меняются сразу, без публикации. */
export function AutomationInfoModal({ automation, opened, onClose }: Props) {
  const update = useUpdateAutomation();
  const [name, setName] = useState(automation.name);
  const [description, setDescription] = useState(automation.description);
  const [localError, setLocalError] = useState<string | null>(null);

  // При каждом открытии — текущие значения.
  useEffect(() => {
    if (!opened) return;
    setName(automation.name);
    setDescription(automation.description);
    setLocalError(null);
    update.reset();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [opened]);

  const errors = fieldErrors(update.error, ["body"]);
  const other = update.error ? unmatchedErrors(update.error, ["body"], ["name", "description"]) : [];
  const generic =
    update.error && isApiError(update.error) && update.error.details.length === 0
      ? userMessage(update.error)
      : null;

  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    const n = name.trim();
    const d = description.trim();
    if (!n) return setLocalError("Название не может быть пустым");
    setLocalError(null);
    if (n === automation.name && d === automation.description) return onClose();
    update.mutate({ id: automation.id, name: n, description: d }, { onSuccess: onClose });
  };

  return (
    <Modal opened={opened} onClose={onClose} title="Название и описание" centered>
      <form onSubmit={submit} noValidate>
        <Stack>
          <TextInput
            label="Название"
            required
            maxLength={200}
            value={name}
            onChange={(e) => setName(e.currentTarget.value)}
            error={localError ?? errors.name}
            data-autofocus
          />
          <Textarea
            label="Описание"
            description={`${description.length} из ${DESCRIPTION_MAX}. Видно в списке автоматизаций.`}
            maxLength={DESCRIPTION_MAX}
            autosize
            minRows={2}
            value={description}
            onChange={(e) => setDescription(e.currentTarget.value)}
            error={errors.description}
          />
          {(generic || other.length > 0) && (
            <Alert color="red" role="alert">
              {generic ?? other.join("; ")}
            </Alert>
          )}
          <Group justify="flex-end">
            <Button variant="default" onClick={onClose}>
              Отмена
            </Button>
            <Button type="submit" loading={update.isPending}>
              Сохранить
            </Button>
          </Group>
        </Stack>
      </form>
    </Modal>
  );
}
