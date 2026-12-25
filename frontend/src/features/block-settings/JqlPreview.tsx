import { Button, Code, Group, Stack, Text } from "@mantine/core";
import { buildJql } from "./jql";

/**
 * «Получится запрос» под фильтрами конструктора Jira и «Редактировать как JQL»: собранный запрос
 * переходит в поле «Свой JQL», его можно дописать руками.
 */
export function JqlPreview({
  settings,
  readonly = false,
  onEdit,
}: {
  settings: Record<string, unknown>;
  readonly?: boolean;
  onEdit: (settings: Record<string, unknown>) => void;
}) {
  let jql = "";
  let error = "";
  try {
    jql = buildJql(settings);
  } catch (e) {
    error = e instanceof Error ? e.message : String(e);
  }
  return (
    <Stack gap={4} className="aa-jql-preview">
      <Group justify="space-between" gap="xs" wrap="nowrap">
        <Text size="xs" fw={700} c="dimmed" tt="uppercase">
          Получится запрос
        </Text>
        {!readonly && !error && (
          <Button
            size="compact-xs"
            variant="default"
            onClick={() => onEdit({ ...settings, mode: "jql", jql })}
          >
            Редактировать как JQL
          </Button>
        )}
      </Group>
      {error ? (
        <Text size="xs" c="red">
          {error}
        </Text>
      ) : (
        <Code block>{jql}</Code>
      )}
      {!error && !String(settings.project ?? "").trim() && (
        <Text size="xs" c="orange">
          Выберите проект — без него блок не запустится.
        </Text>
      )}
    </Stack>
  );
}
