import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, unwrap } from "../client";

const linkKey = (id: string) => ["template-link", id];
const path = (id: string) => ({ params: { path: { automation_id: id } } });

/** Действующая ссылка «Поделиться шаблоном» (null — нет). */
export function useTemplateLink(automationId: string, enabled: boolean) {
  return useQuery({
    queryKey: linkKey(automationId),
    queryFn: () => unwrap(api.GET("/api/v1/automations/{automation_id}/share", path(automationId))),
    enabled,
  });
}

/** Создать ссылку или обновить снимок схемы (ссылка та же). */
export function useShareTemplate(automationId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => unwrap(api.POST("/api/v1/automations/{automation_id}/share", path(automationId))),
    onSuccess: (link) => qc.setQueryData(linkKey(automationId), link),
  });
}

export function useRevokeTemplate(automationId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => unwrap(api.DELETE("/api/v1/automations/{automation_id}/share", path(automationId))),
    onSuccess: () => qc.setQueryData(linkKey(automationId), null),
  });
}

/** Шаблон по ссылке /t/<token>. */
export function useTemplate(token: string) {
  return useQuery({
    queryKey: ["template", token],
    queryFn: () => unwrap(api.GET("/api/v1/templates/{token}", { params: { path: { token } } })),
    retry: false,
  });
}

export function useCopyTemplate(token: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (groupId: string | null) =>
      unwrap(
        api.POST("/api/v1/templates/{token}/copy", {
          params: { path: { token } },
          body: { group_id: groupId },
        }),
      ),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["automations"] }),
  });
}
