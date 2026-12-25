import { Avatar } from "@mantine/core";
import type { User } from "../api/types";

const initials = (name: string) =>
  name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((w) => w[0]!.toUpperCase())
    .join("") || "?";

/**
 * Фото профиля из Telegram (GET /auth/me/avatar), пока грузится или если фото нет — инициалы.
 * Размер задан заранее, поэтому вёрстка не прыгает. ?u= — чтобы после смены аккаунта
 * в этом браузере не показалось чужое фото из кэша.
 */
export function UserAvatar({ user, size }: { user: User; size: number }) {
  return (
    <Avatar
      size={size}
      radius="xl"
      color="initials"
      name={user.name}
      src={`/api/v1/auth/me/avatar?u=${user.telegram_id}`}
      alt={user.name}
      imageProps={{ loading: "lazy", decoding: "async" }}
    >
      {initials(user.name)}
    </Avatar>
  );
}
