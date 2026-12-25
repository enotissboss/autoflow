import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, unwrap } from "../client";

const spendingKey = (id: string) => ["ai-spending", id];

const fetchSpending = (id: string, refresh: boolean) =>
  unwrap(
    api.GET("/api/v1/credentials/{credential_id}/ai-spending", {
      params: { path: { credential_id: id }, query: { refresh } },
    }),
  );

/** Расходы подключения OpenRouter (бэкенд кэширует данные OpenRouter на несколько минут). */
export function useAiSpending(id: string) {
  return useQuery({
    queryKey: spendingKey(id),
    queryFn: () => fetchSpending(id, false),
    staleTime: 60_000,
  });
}

/** «Обновить»: спросить OpenRouter заново, мимо кэша бэкенда. */
export function useRefreshAiSpending(id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => fetchSpending(id, true),
    onSuccess: (data) => qc.setQueryData(spendingKey(id), data),
  });
}

/** Модели OpenRouter с ценами (бэкенд кэширует каталог около часа). */
export function useAiModels() {
  return useQuery({
    queryKey: ["ai-models"],
    queryFn: () => unwrap(api.GET("/api/v1/ai/models")),
    staleTime: 60 * 60_000,
    retry: false,
  });
}
