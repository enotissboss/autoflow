import { Alert, Button, Stack, Text } from "@mantine/core";
import { useEffect } from "react";
import { userMessage } from "../../api/errors";
import { useCheckSheet } from "../../api/queries/credentials";

type Props = { credentialId: unknown; spreadsheet: unknown };

/**
 * «Проверить доступ» под настройками блока Google Таблиц: открывает ли выбранный сервисный аккаунт
 * таблицу. Ссылка из данных ({{ … }}) известна только при запуске — тогда не проверяем.
 */
export function SheetAccessCheck({ credentialId, spreadsheet }: Props) {
  const check = useCheckSheet();
  const id = typeof credentialId === "string" ? credentialId : "";
  const sheet = typeof spreadsheet === "string" ? spreadsheet.trim() : "";
  const fromData = sheet.includes("{{");
  const { reset } = check;

  // Сменили подключение или таблицу — прошлый результат уже не про них.
  useEffect(() => reset(), [id, sheet, reset]);

  const result = check.data;
  return (
    <Stack gap={6}>
      <Button
        variant="default"
        size="xs"
        disabled={!id || !sheet || fromData}
        loading={check.isPending}
        onClick={() => check.mutate({ id, spreadsheet: sheet })}
      >
        Проверить доступ к таблице
      </Button>
      {fromData ? (
        <Text size="xs" c="dimmed">
          Таблица берётся из данных — доступ проверится при запуске.
        </Text>
      ) : !id || !sheet ? (
        <Text size="xs" c="dimmed">
          Выберите подключение и вставьте ссылку на таблицу, чтобы проверить доступ.
        </Text>
      ) : null}
      {result && (
        <Alert color={result.ok ? "green" : "red"} p="xs">
          <Text size="sm">{result.message}</Text>
        </Alert>
      )}
      {check.error && (
        <Alert color="orange" p="xs">
          <Text size="sm">Проверить не удалось: {userMessage(check.error)}</Text>
        </Alert>
      )}
    </Stack>
  );
}
