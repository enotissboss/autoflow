import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useSpace } from "../../app/space";
import { api, unwrap } from "../client";
import type { GroupInviteCreate, GroupUpdate } from "../types";

const gpath = (id: string) => ({ params: { path: { group_id: id } } });

export function useGroups(options: { enabled?: boolean } = {}) {
  return useQuery({
    queryKey: ["groups"],
    queryFn: () => unwrap(api.GET("/api/v1/groups")),
    staleTime: 30_000,
    ...options,
  });
}

export function useGroup(id: string | undefined) {
  return useQuery({
    queryKey: ["group", id],
    queryFn: () => unwrap(api.GET("/api/v1/groups/{group_id}", gpath(id!))),
    enabled: !!id,
  });
}

/** После любого изменения группы — обновить и её, и список групп в переключателе. */
function useGroupMutation<V>(fn: (vars: V) => Promise<unknown>) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["groups"] });
      qc.invalidateQueries({ queryKey: ["group"] });
      qc.invalidateQueries({ queryKey: ["group-invites"] });
    },
  });
}

export const useCreateGroup = () =>
  useGroupMutation((body: { name: string; description: string }) =>
    unwrap(api.POST("/api/v1/groups", { body })),
  );

export const useUpdateGroup = (id: string) =>
  useGroupMutation((body: GroupUpdate) => unwrap(api.PATCH("/api/v1/groups/{group_id}", { ...gpath(id), body })));

export const useDeleteGroup = (id: string) =>
  useGroupMutation((name: string) =>
    unwrap(api.POST("/api/v1/groups/{group_id}/delete", { ...gpath(id), body: { name } })),
  );

const mpath = (id: string, userId: string) => ({ params: { path: { group_id: id, user_id: userId } } });

export const useSetMemberRole = (id: string) =>
  useGroupMutation(({ userId, role }: { userId: string; role: "editor" | "viewer" }) =>
    unwrap(api.PATCH("/api/v1/groups/{group_id}/members/{user_id}", { ...mpath(id, userId), body: { role } })),
  );

export const useRemoveMember = (id: string) =>
  useGroupMutation((userId: string) =>
    unwrap(api.DELETE("/api/v1/groups/{group_id}/members/{user_id}", mpath(id, userId))),
  );

export function useInvites(id: string, enabled: boolean) {
  return useQuery({
    queryKey: ["group-invites", id],
    queryFn: () => unwrap(api.GET("/api/v1/groups/{group_id}/invites", gpath(id))),
    enabled,
  });
}

export const useCreateInvite = (id: string) =>
  useGroupMutation((body: GroupInviteCreate) =>
    unwrap(api.POST("/api/v1/groups/{group_id}/invites", { ...gpath(id), body })),
  );

export const useRevokeInvite = (id: string) =>
  useGroupMutation((inviteId: string) =>
    unwrap(
      api.DELETE("/api/v1/groups/{group_id}/invites/{invite_id}", {
        params: { path: { group_id: id, invite_id: inviteId } },
      }),
    ),
  );

export const useOfferOwnership = (id: string) =>
  useGroupMutation((userId: string | null) =>
    unwrap(api.POST("/api/v1/groups/{group_id}/transfer", { ...gpath(id), body: { user_id: userId } })),
  );

export const useAcceptOwnership = (id: string) =>
  useGroupMutation(() => unwrap(api.POST("/api/v1/groups/{group_id}/transfer/accept", gpath(id))));

const tpath = (token: string) => ({ params: { path: { token } } });

export function useInvitePreview(token: string | undefined) {
  return useQuery({
    queryKey: ["invite", token],
    queryFn: () => unwrap(api.GET("/api/v1/invites/{token}", tpath(token!))),
    enabled: !!token,
    retry: false,
  });
}

export const useAcceptInvite = () =>
  useGroupMutation((token: string) => unwrap(api.POST("/api/v1/invites/{token}/accept", tpath(token))));

/** Фото участника группы (через сервер, только участникам). */
export const memberAvatarUrl = (groupId: string, userId: string) =>
  `/api/v1/groups/${groupId}/members/${userId}/avatar`;

/** Группа выбранного пространства (undefined — «Личное» или список ещё грузится). */
export function useCurrentGroup() {
  const space = useSpace();
  const groups = useGroups();
  return space ? groups.data?.items.find((g) => g.id === space) : undefined;
}

export const useRequestCredential = (id: string) =>
  useMutation({
    mutationFn: (body: { type: string; comment: string }) =>
      unwrap(api.POST("/api/v1/groups/{group_id}/credential-requests", { ...gpath(id), body })),
  });

export function useGroupAudit(id: string, enabled: boolean) {
  return useQuery({
    queryKey: ["group-audit", id],
    queryFn: () =>
      unwrap(api.GET("/api/v1/groups/{group_id}/audit", { params: { path: { group_id: id }, query: { limit: 50 } } })),
    enabled,
  });
}

export const useAppointOwner = (id: string) =>
  useGroupMutation((userId: string) =>
    unwrap(api.POST("/api/v1/groups/{group_id}/appoint-owner", { ...gpath(id), body: { user_id: userId } })),
  );
