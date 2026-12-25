import type { GroupRole } from "../api/types";

/** Роль в группе словами. */
export const ROLE_LABEL: Record<GroupRole, string> = {
  owner: "владелец",
  editor: "редактор",
  viewer: "наблюдатель",
};
