import { useCallback } from "react";
import { keepPreviousData, useMutation, useQueries, useQuery, useQueryClient } from "@tanstack/react-query";
import { getSpace, useSpace } from "../../app/space";
import { api, unwrap } from "../client";
import type {
  Automation,
  AutomationCreate,
  AutomationStatus,
  AutomationUpdate,
  Draft,
  DraftUpdate,
  Graph,
  TestRunRequest,
} from "../types";

export type AutomationsParams = {
  limit?: number;
  offset?: number;
  status?: AutomationStatus;
  search?: string;
  /** Режим администратора в «Личном»: только личные или только групповые. */
  owner_kind?: "person" | "group";
};

const path = (id: string) => ({ params: { path: { automation_id: id } } });

/** Автоматизации выбранного пространства (личное или группа). */
export function useAutomations(params: AutomationsParams) {
  const space = useSpace();
  const query = { ...params, group_id: space ?? undefined };
  return useQuery({
    queryKey: ["automations", query],
    queryFn: () => unwrap(api.GET("/api/v1/automations", { params: { query } })),
    placeholderData: keepPreviousData,
  });
}

const automationQuery = (id: string | undefined) => ({
  queryKey: ["automation", id],
  queryFn: () => unwrap(api.GET("/api/v1/automations/{automation_id}", path(id!))),
});

export function useAutomation(id: string | undefined) {
  return useQuery({ ...automationQuery(id), enabled: !!id });
}

/** Свежий черновик с сервера (мимо кэша) — для разбора 409 при автосохранении. */
export function useFetchDraft(id: string) {
  const qc = useQueryClient();
  return useCallback(
    async (): Promise<Draft> => (await qc.fetchQuery({ ...automationQuery(id), staleTime: 0 })).draft,
    [qc, id],
  );
}

/** Запрос одной версии; общий для редактора и списка версий. */
export const versionQuery = (id: string, version: number) => ({
  queryKey: ["automation", id, "version", version],
  queryFn: () =>
    unwrap(
      api.GET("/api/v1/automations/{automation_id}/versions/{version}", {
        params: { path: { automation_id: id, version } },
      }),
    ),
  staleTime: Infinity, // версии неизменяемы
});

export function useAutomationVersion(id: string | undefined, version: number | null | undefined) {
  return useQuery({
    ...versionQuery(id!, version!),
    enabled: !!id && typeof version === "number",
  });
}

/**
 * Последние опубликованные версии (новые первыми). Ручки списка версий на бэкенде пока нет,
 * поэтому берём версии latest…1 по одной — номера идут подряд.
 */
export function useAutomationVersions(id: string, latest: number | null, limit = 20) {
  const numbers = latest ? Array.from({ length: Math.min(latest, limit) }, (_, i) => latest - i) : [];
  return useQueries({ queries: numbers.map((v) => versionQuery(id, v)) });
}

export function useCreateAutomation() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: AutomationCreate) =>
      unwrap(api.POST("/api/v1/automations", { body: { group_id: getSpace(), ...body } })),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["automations"] }),
  });
}

/** «Создать из шаблона»: новая автоматизация и сразу её собранный черновик. */
export function useCreateFromTemplate() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ graph, ...body }: AutomationCreate & { graph: Graph }) => {
      const a = await unwrap(api.POST("/api/v1/automations", { body: { group_id: getSpace(), ...body } }));
      const draft = await unwrap(
        api.PUT("/api/v1/automations/{automation_id}/draft", {
          ...path(a.id),
          body: { graph, base_revision: a.draft.revision },
        }),
      );
      return { ...a, draft };
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: ["automations"] }),
  });
}

/** Название и описание: без публикации; черновик и его revision не трогаем — конфликта не будет. */
export function useUpdateAutomation() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, ...body }: AutomationUpdate & { id: string }) =>
      unwrap(api.PATCH("/api/v1/automations/{automation_id}", { ...path(id), body })),
    onSuccess: (a) => {
      qc.setQueryData<Automation>(["automation", a.id], (old) =>
        old ? { ...old, ...a, draft: old.draft } : old,
      );
      qc.invalidateQueries({ queryKey: ["automations"] });
    },
  });
}

export function useDeleteAutomation() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => unwrap(api.DELETE("/api/v1/automations/{automation_id}", path(id))),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["automations"] });
      qc.invalidateQueries({ queryKey: ["recent-automations"] });
    },
  });
}

export function useSetAutomationActive() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, active }: { id: string; active: boolean }) =>
      unwrap(
        active
          ? api.POST("/api/v1/automations/{automation_id}/activate", path(id))
          : api.POST("/api/v1/automations/{automation_id}/deactivate", path(id)),
      ),
    onSuccess: (a) => {
      qc.setQueryData<Automation>(["automation", a.id], (old) =>
        old ? { ...old, ...a, draft: old.draft } : a,
      );
      qc.invalidateQueries({ queryKey: ["automations"] });
    },
  });
}

export function useSaveDraft(id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: DraftUpdate) =>
      unwrap(api.PUT("/api/v1/automations/{automation_id}/draft", { ...path(id), body })),
    // Новая ревизия — и в кэш: иначе повторно открытый редактор возьмёт старую и получит 409.
    onSuccess: (draft) =>
      qc.setQueryData<Automation>(["automation", id], (old) => (old ? { ...old, draft } : old)),
  });
}

export function usePublish(id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => unwrap(api.POST("/api/v1/automations/{automation_id}/publish", path(id))),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["automation", id], exact: true });
      qc.invalidateQueries({ queryKey: ["automations"] });
    },
  });
}

export function useTestRun(id: string) {
  return useMutation({
    mutationFn: (body: TestRunRequest) =>
      unwrap(api.POST("/api/v1/automations/{automation_id}/test-run", { ...path(id), body })),
  });
}

/** Копия схемы группы в личные автоматизации (без подключений и истории). */
export function useCopyAutomation() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => unwrap(api.POST("/api/v1/automations/{automation_id}/copy", path(id))),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["automations"] }),
  });
}

/** Перенос личной автоматизации в группу: подключения заменяются на групповые того же типа. */
export function useMoveAutomation() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({
      id,
      ...body
    }: {
      id: string;
      group_id: string;
      credentials: Record<string, string | null>;
    }) => unwrap(api.POST("/api/v1/automations/{automation_id}/move", { ...path(id), body })),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["automations"] }),
  });
}

/** Сводка пространства за 7 дней для главной (дашборд). */
export function useDashboard() {
  const space = useSpace();
  const query = space ? { group_id: space } : {};
  return useQuery({
    queryKey: ["dashboard", query],
    queryFn: () => unwrap(api.GET("/api/v1/dashboard", { params: { query } })),
    staleTime: 60_000,
  });
}
