import { StatusScreen, StatusText } from "./StatusScreen";

export function BlockedPage() {
  return (
    <StatusScreen title="Доступ запрещён">
      <StatusText>
        Администратор закрыл вам доступ к сервису. Если это ошибка, свяжитесь с администратором.
      </StatusText>
    </StatusScreen>
  );
}
