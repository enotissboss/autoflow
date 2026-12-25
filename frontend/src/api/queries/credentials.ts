import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { getSpace, useSpace } from "../../app/space";
import { api, unwrap } from "../client";
import type { CredentialCreate, TelegramAccountStart, TelegramAccountStep } from "../types";

const path = (id: string) => ({ params: { path: { credential_id: id } } });

export function useCredentialTypes() {
  return useQuery({
    queryKey: ["credential-types"],
    queryFn: () => unwrap(api.GET("/api/v1/credential-types")),
    staleTime: 5 * 60_000,
  });
}

/** Подключения выбранного пространства: личные или группы (их видят все участники). */
/** С automationId — подключения, доступные этой автоматизации (её группы или её владельца). */
export function useCredentials(type?: string | null, automationId?: string) {
  const space = useSpace();
  const scope = automationId ? { automation_id: automationId } : space ? { group_id: space } : {};
  const query = { ...(type ? { type } : {}), ...scope };
  return useQuery({
    queryKey: ["credentials", query],
    queryFn: () => unwrap(api.GET("/api/v1/credentials", { params: { query } })),
  });
}

export function useCreateCredential() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: CredentialCreate) =>
      unwrap(api.POST("/api/v1/credentials", { body: { group_id: getSpace(), ...body } })),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["credentials"] }),
  });
}

/** Переименование (PATCH): мастер называет бота его @username. */
export function useRenameCredential() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, name }: { id: string; name: string }) =>
      unwrap(api.PATCH("/api/v1/credentials/{credential_id}", { ...path(id), body: { name } })),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["credentials"] }),
  });
}

export function useDeleteCredential() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => unwrap(api.DELETE("/api/v1/credentials/{credential_id}", path(id))),
    onSuccess: async () => {
      await Promise.all(
        [
          "credentials",
          "credential-usages",
          "automations",
          "automation",
          "dashboard",
          "recent-automations",
        ].map((key) => qc.invalidateQueries({ queryKey: [key] })),
      );
    },
  });
}

/** Сведения подключения в развёрнутой строке: живая проверка, только пока строка раскрыта. */
export function useCredentialInfo(id: string, enabled: boolean) {
  return useQuery({
    queryKey: ["credential-info", id],
    queryFn: () => unwrap(api.GET("/api/v1/credentials/{credential_id}/info", path(id))),
    enabled,
    staleTime: 5 * 60_000,
    retry: false,
  });
}

/** Автоматизации, в которых используется подключение. */
export function useCredentialUsages(id: string, enabled: boolean) {
  return useQuery({
    queryKey: ["credential-usages", id],
    queryFn: () => unwrap(api.GET("/api/v1/credentials/{credential_id}/usages", path(id))),
    enabled,
  });
}

export function useTestCredential() {
  return useMutation({
    mutationFn: (id: string) => unwrap(api.POST("/api/v1/credentials/{credential_id}/test", path(id))),
  });
}

/** «Проверить доступ» в блоках Google Таблиц: открывает ли сервисный аккаунт таблицу. */
export function useCheckSheet() {
  return useMutation({
    mutationFn: ({ id, spreadsheet }: { id: string; spreadsheet: string }) =>
      unwrap(
        api.POST("/api/v1/credentials/{credential_id}/check-sheet", { ...path(id), body: { spreadsheet } }),
      ),
  });
}

/** Подарить подключение группе или человеку (ТЗ «удобство», п. 4). */
export function useTransferCredential() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({
      id,
      ...body
    }: {
      id: string;
      group_id: string | null;
      username: string | null;
      automation_ids: string[];
    }) => unwrap(api.POST("/api/v1/credentials/{credential_id}/transfer", { ...path(id), body })),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["credentials"] });
      qc.invalidateQueries({ queryKey: ["automations"] });
    },
  });
}

const loginPath = (id: string) => ({ params: { path: { login_id: id } } });

/** Аккаунт Telegram (юзербот): номер → код из Telegram → пароль двухэтапной проверки. */
export function useTelegramAccountLogin() {
  const qc = useQueryClient();
  const done = (step: TelegramAccountStep) => {
    if (step.step === "done") qc.invalidateQueries({ queryKey: ["credentials"] });
    return step;
  };
  const start = useMutation({
    mutationFn: (body: TelegramAccountStart) =>
      unwrap(
        api.POST("/api/v1/credentials/telegram-account/login", { body: { group_id: getSpace(), ...body } }),
      ),
  });
  const code = useMutation({
    mutationFn: ({ loginId, code }: { loginId: string; code: string }) =>
      unwrap(
        api.POST("/api/v1/credentials/telegram-account/login/{login_id}/code", {
          ...loginPath(loginId),
          body: { code },
        }),
      ).then(done),
  });
  const password = useMutation({
    mutationFn: ({ loginId, password }: { loginId: string; password: string }) =>
      unwrap(
        api.POST("/api/v1/credentials/telegram-account/login/{login_id}/password", {
          ...loginPath(loginId),
          body: { password },
        }),
      ).then(done),
  });
  const cancel = (loginId: string) =>
    api
      .DELETE("/api/v1/credentials/telegram-account/login/{login_id}", loginPath(loginId))
      .catch(() => undefined);
  return { start, code, password, cancel };
}

/** Список сервиса для поля блока (воронки, стадии, базы Notion, цели Метрики, папки почты). */
export function useCredentialOptions(id: string | null, kind: string, parent: string) {
  return useQuery({
    queryKey: ["credential-options", id, kind, parent],
    queryFn: () =>
      unwrap(
        api.POST("/api/v1/credentials/{credential_id}/options", { ...path(id!), body: { kind, parent } }),
      ),
    enabled: !!id,
    staleTime: 5 * 60_000,
    retry: false,
  });
}
