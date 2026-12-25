import { keepPreviousData, useQueries, useQuery } from "@tanstack/react-query";
import { api, unwrap } from "../client";
import type { ExecutionStatus } from "../types";
import { useSpace } from "../../app/space";

export type ExecutionsParams = {
  limit?: number;
  offset?: number;
  automation_id?: string;
  status?: ExecutionStatus;
  from?: string;
  to?: string;
};

export const isRunning = (s: ExecutionStatus | undefined) => s === "queued" || s === "running";

/** Запуски: одной автоматизации или (без automation_id) выбранного пространства. */
export function useExecutions(params: ExecutionsParams, { enabled = true }: { enabled?: boolean } = {}) {
  const space = useSpace();
  const query = params.automation_id ? params : { ...params, group_id: space ?? undefined };
  return useQuery({
    enabled,
    queryKey: ["executions", query],
    queryFn: () => unwrap(api.GET("/api/v1/executions", { params: { query } })),
    placeholderData: keepPreviousData,
  });
}

/** Детали нескольких запусков (уже завершённых — без опроса): чаты из прошлых запусков. */
export function useExecutionDetails(ids: string[]) {
  return useQueries({
    queries: ids.map((id) => ({
      queryKey: ["execution", id],
      queryFn: () =>
        unwrap(api.GET("/api/v1/executions/{execution_id}", { params: { path: { execution_id: id } } })),
      staleTime: 5 * 60_000,
    })),
  });
}

/** Детали запуска. Пока статус queued/running — опрашиваем раз в 1,5 с, ждущий событие — раз в 10 с. */
export function useExecution(id: string | null | undefined) {
  return useQuery({
    queryKey: ["execution", id],
    queryFn: () =>
      unwrap(api.GET("/api/v1/executions/{execution_id}", { params: { path: { execution_id: id! } } })),
    enabled: !!id,
    refetchInterval: (q) => {
      const status = q.state.data?.status;
      if (isRunning(status)) return 1500;
      return status === "waiting" ? 10_000 : false;
    },
  });
}
