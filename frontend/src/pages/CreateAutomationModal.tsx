import { Alert, Button, Group, Modal, Stack, TextInput, Textarea } from "@mantine/core";
import { useState } from "react";
import { fieldErrors, isApiError, unmatchedErrors, userMessage } from "../api/errors";
import { useCreateAutomation } from "../api/queries/automations";
import type { Automation } from "../api/types";
import { DESCRIPTION_MAX } from "./AutomationInfoModal";

type Props = { opened: boolean; onClose: () => void; onCreated: (a: Automation) => void };

export function CreateAutomationModal({ opened, onClose, onCreated }: Props) {
  const create = useCreateAutomation();
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [localError, setLocalError] = useState<string | null>(null);

  const errors = fieldErrors(create.error, ["body"]);
  const other = create.error ? unmatchedErrors(create.error, ["body"], ["name", "description"]) : [];
  const generic =
    create.error && isApiError(create.error) && create.error.details.length === 0
      ? userMessage(create.error)
      : null;

  const close = () => {
    create.reset();
    setLocalError(null);
    setName("");
    setDescription("");
    onClose();
  };

  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!name.trim()) return setLocalError("Обязательное поле");
    setLocalError(null);
    create.mutate(
      { name: name.trim(), description: description.trim() },
      {
        onSuccess: (a) => {
          close();
          onCreated(a);
        },
      },
    );
  };

  return (
    <Modal opened={opened} onClose={close} title="Новая автоматизация" centered>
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
            <Button variant="default" onClick={close}>
              Отмена
            </Button>
            <Button type="submit" loading={create.isPending}>
              Создать
            </Button>
          </Group>
        </Stack>
      </form>
    </Modal>
  );
}
