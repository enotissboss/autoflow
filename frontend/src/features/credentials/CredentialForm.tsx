import { Alert, Button, Group, Select, Stack, Text, TextInput } from "@mantine/core";
import Form from "@rjsf/core";
import type { ErrorSchema, RJSFSchema, UiSchema } from "@rjsf/utils";
import validator from "@rjsf/validator-ajv8";
import { useMemo, useRef, useState } from "react";
import { fieldErrors, isApiError, userMessage } from "../../api/errors";
import { useCreateCredential } from "../../api/queries/credentials";
import type { Credential, CredentialType } from "../../api/types";
import { localizeErrors } from "../block-settings/errorText";

type Props = {
  types: CredentialType[];
  initialType?: string | null;
  onCancel: () => void;
  onCreated: (c: Credential) => void;
};

/** Форма нового подключения: имя + секретные поля по data_schema типа (@rjsf). */
export function CredentialForm({ types, initialType, onCancel, onCreated }: Props) {
  const create = useCreateCredential();
  const [type, setType] = useState<string | null>(
    types.find((t) => t.type === initialType)?.type ?? (types.length === 1 ? types[0].type : null),
  );
  const [name, setName] = useState("");
  const [nameError, setNameError] = useState<string | null>(null);
  const [data, setData] = useState<Record<string, unknown>>({});
  const formRef = useRef<Form>(null);
  const def = types.find((t) => t.type === type);

  const schema = def?.data_schema as RJSFSchema | undefined;
  const uiSchema = useMemo<UiSchema>(() => {
    const ui: UiSchema = { "ui:submitButtonOptions": { norender: true } };
    // Секретные поля (writeOnly) — как пароль; длинные (JSON-ключ) — многострочные.
    for (const [k, p] of Object.entries((schema?.properties ?? {}) as Record<string, RJSFSchema>)) {
      if (p.writeOnly)
        ui[k] = { "ui:widget": /json/i.test(k) ? "textarea" : "password", "ui:options": { rows: 6 } };
    }
    return ui;
  }, [schema]);

  const serverName =
    fieldErrors(create.error, ["body", "name"])[""] ?? fieldErrors(create.error, ["body"]).name;
  const extraErrors = useMemo(() => {
    const errs = fieldErrors(create.error, ["body", "data"]);
    return Object.fromEntries(Object.entries(errs).map(([k, v]) => [k, { __errors: [v] }])) as ErrorSchema;
  }, [create.error]);
  const generic =
    create.error && !(isApiError(create.error) && create.error.details.length > 0)
      ? userMessage(create.error)
      : null;

  const submit = () => {
    if (!name.trim()) return setNameError("Обязательное поле");
    setNameError(null);
    if (!def || !formRef.current?.validateForm()) return;
    create.mutate({ type: def.type, name: name.trim(), data }, { onSuccess: onCreated });
  };

  return (
    <Stack>
      <Select
        label="Тип подключения"
        required
        data={types.map((t) => ({ value: t.type, label: t.title }))}
        value={type}
        onChange={(v) => {
          setType(v);
          setData({});
        }}
        comboboxProps={{ withinPortal: true }}
      />
      {def && (
        <>
          <Text size="sm" c="dimmed">
            {def.description}
          </Text>
          <TextInput
            label="Название"
            required
            placeholder="Например: Бот отдела продаж"
            value={name}
            onChange={(e) => setName(e.currentTarget.value)}
            error={nameError ?? serverName}
            maxLength={200}
          />
          <Form
            ref={formRef}
            className="aa-rjsf"
            schema={schema!}
            uiSchema={uiSchema}
            formData={data}
            validator={validator}
            extraErrors={extraErrors}
            showErrorList={false}
            transformErrors={localizeErrors}
            noHtml5Validate
            onChange={(e) => setData((e.formData ?? {}) as Record<string, unknown>)}
          />
          <Text size="xs" c="dimmed">
            Секрет хранится на сервере и после сохранения больше не показывается.
          </Text>
        </>
      )}
      {generic && (
        <Alert color="red" role="alert">
          {generic}
        </Alert>
      )}
      <Group justify="flex-end">
        <Button variant="default" onClick={onCancel}>
          Отмена
        </Button>
        <Button onClick={submit} loading={create.isPending} disabled={!def}>
          Сохранить
        </Button>
      </Group>
    </Stack>
  );
}
