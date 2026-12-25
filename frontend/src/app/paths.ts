import type { User } from "../api/types";

export const HOME = "/automations";

/** Экран, который соответствует статусу пользователя. */
export function pathForUser(user: Pick<User, "status">) {
  if (user.status === "pending") return "/pending";
  if (user.status === "blocked") return "/blocked";
  return HOME;
}
