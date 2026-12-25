import { Button, Stack, Text, Title } from "@mantine/core";
import { Link } from "react-router-dom";

export function NotFoundPage() {
  return (
    <Stack align="center" py="xl">
      <Title order={3}>Страница не найдена</Title>
      <Text c="dimmed">Проверьте адрес или вернитесь к списку автоматизаций.</Text>
      <Button component={Link} to="/automations">
        К автоматизациям
      </Button>
    </Stack>
  );
}
