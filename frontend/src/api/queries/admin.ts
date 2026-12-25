import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, unwrap } from "../client";
import type { UserStatus } from "../types";

export type AdminUsersParams = { status?: UserStatus; search?: string; limit?: number; offset?: number };

export function useAdminUsers(
  params: AdminUsersParams,
  options: { enabled?: boolean; refetchInterval?: number } = {},
) {
  return useQuery({
    queryKey: ["admin-users", params],
    queryFn: () => unwrap(api.GET("/api/v1/admin/users", { params: { query: params } })),
    placeholderData: keepPreviousData,
    ...options,
  });
}

function useUserDecision(action: "approve" | "block") {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (userId: string) =>
      unwrap(
        action === "approve"
          ? api.POST("/api/v1/admin/users/{user_id}/approve", { params: { path: { user_id: userId } } })
          : api.POST("/api/v1/admin/users/{user_id}/block", { params: { path: { user_id: userId } } }),
      ),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["admin-users"] }),
  });
}

export const useApproveUser = () => useUserDecision("approve");
export const useBlockUser = () => useUserDecision("block");

/** «Проверка системы»: только по кнопке (enabled: false + refetch). */
export function useSystemCheck() {
  return useQuery({
    queryKey: ["admin-system-check"],
    queryFn: () => unwrap(api.GET("/api/v1/admin/system-check")),
    enabled: false,
    retry: false,
  });
}

export type ArchiveParams = { search?: string; limit?: number; offset?: number };

export function useArchive(params: ArchiveParams, options: { enabled?: boolean } = {}) {
  return useQuery({
    queryKey: ["admin-archive", params],
    queryFn: () => unwrap(api.GET("/api/v1/admin/archive", { params: { query: params } })),
    placeholderData: keepPreviousData,
    ...options,
  });
}

export function useArchivedSchema(archiveId: string | null) {
  return useQuery({
    queryKey: ["admin-archive", "detail", archiveId],
    queryFn: () =>
      unwrap(api.GET("/api/v1/admin/archive/{archive_id}", { params: { path: { archive_id: archiveId! } } })),
    enabled: !!archiveId,
  });
}

export function useRestoreArchived() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (archiveId: string) =>
      unwrap(
        api.POST("/api/v1/admin/archive/{archive_id}/restore", { params: { path: { archive_id: archiveId } } }),
      ),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["automations"] }),
  });
}

export function useDeleteArchived() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (archiveId: string) =>
      unwrap(api.DELETE("/api/v1/admin/archive/{archive_id}", { params: { path: { archive_id: archiveId } } })),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["admin-archive"] }),
  });
}

/** Администраторы и главный владелец (раздел «Администраторы», ТЗ «удобство», п. 2). */
export function useAdmins(enabled: boolean) {
  return useQuery({
    queryKey: ["admin-admins"],
    queryFn: () => unwrap(api.GET("/api/v1/admin/admins")),
    enabled,
  });
}

export function useSetAdminRole() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ userId, admin }: { userId: string; admin: boolean }) =>
      unwrap(
        api.POST("/api/v1/admin/users/{user_id}/role", { params: { path: { user_id: userId } }, body: { admin } }),
      ),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["admin-admins"] });
      qc.invalidateQueries({ queryKey: ["admin-users"] });
    },
  });
}

export function useOfferSuperadmin() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (username: string) => unwrap(api.POST("/api/v1/admin/superadmin/offer", { body: { username } })),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["admin-admins"] }),
  });
}
