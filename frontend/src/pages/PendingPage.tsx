import { Button, Text } from "@mantine/core";
import { useMe } from "../api/queries/auth";
import { StatusScreen, StatusText } from "./StatusScreen";

export function PendingPage() {
  // Автоопрос раз в 15 с: как только администратор одобрит, guard уведёт в приложение.
  const me = useMe({ refetchInterval: 15_000 });
  return (
    <StatusScreen
      title="Заявка на рассмотрении"
      actions={
        <Button onClick={() => me.refetch()} loading={me.isFetching}>
          Проверить снова
        </Button>
      }
    >
      {me.data && (
        <Text>
          {me.data.name}
          {me.data.username ? ` (@${me.data.username})` : ""}
        </Text>
      )}
      <StatusText>Администратор проверит заявку, бот входа сообщит о решении.</StatusText>
    </StatusScreen>
  );
}
