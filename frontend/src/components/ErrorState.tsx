import { Alert, Button, Group, Text } from "@mantine/core";
import { isApiError, userMessage } from "../api/errors";

export function ErrorState({
  error,
  onRetry,
  title = "Не удалось загрузить",
}: {
  error: unknown;
  onRetry?: () => void;
  title?: string;
}) {
  const requestId = isApiError(error) && !error.isServerError ? error.requestId : null;
  return (
    <Alert color="red" title={title} role="alert">
      <Text size="sm">{userMessage(error)}</Text>
      {requestId && (
        <Text size="xs" c="dimmed" mt={4}>
          Код запроса: {requestId}
        </Text>
      )}
      {onRetry && (
        <Group mt="sm">
          <Button size="xs" variant="light" color="red" onClick={onRetry}>
            Повторить
          </Button>
        </Group>
      )}
    </Alert>
  );
}
