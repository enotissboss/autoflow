import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api, unwrap } from "../api/client";
import { useMe } from "../api/queries/auth";
import type { User } from "../api/types";

/** Администратор или главный владелец (режим может быть выключен). */
export const isAdminRole = (u: Pick<User, "role"> | undefined) => u?.role === "admin" || u?.role === "superadmin";

/**
 * Режим администратора (ТЗ «удобство», п. 2): без него админ — обычный пользователь,
 * с ним — «Админка», все автоматизации и группы. Живёт 8 часов или до выхода (на сервере).
 */
export function useAdminMode() {
  const me = useMe();
  const isAdmin = isAdminRole(me.data);
  return {
    isAdmin,
    on: isAdmin && !!me.data?.admin_mode,
    superadmin: me.data?.role === "superadmin",
  };
}

export function useSetAdminMode() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (on: boolean) => unwrap(api.POST("/api/v1/auth/admin-mode", { body: { on } })),
    // Меняется всё, что видно: списки, группы, права — перечитываем все запросы.
    onSuccess: () => qc.invalidateQueries(),
  });
}

export function useAcceptSuperadmin() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => unwrap(api.POST("/api/v1/auth/superadmin/accept")),
    onSuccess: () => qc.invalidateQueries(),
  });
}
