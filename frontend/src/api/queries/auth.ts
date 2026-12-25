import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, unwrap } from "../client";
import { isApiError } from "../errors";
import type { User } from "../types";

export const meKey = ["me"] as const;

export function useMe(options: { refetchInterval?: number } = {}) {
  return useQuery({
    queryKey: meKey,
    queryFn: () => unwrap(api.GET("/api/v1/auth/me")),
    retry: (count, e) => !(isApiError(e) && e.status < 500) && count < 2,
    staleTime: 30_000,
    refetchInterval: options.refetchInterval,
  });
}

export function useStartTelegramLogin() {
  return useMutation({
    mutationFn: () => unwrap(api.POST("/api/v1/auth/telegram/start")),
  });
}

export function usePollTelegramLogin() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (token: string) => unwrap(api.POST("/api/v1/auth/telegram/poll", { body: { token } })),
    onSuccess: (res) => {
      if (res.status === "confirmed" && res.user) qc.setQueryData<User>(meKey, res.user);
    },
  });
}

export function useLogout() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => unwrap(api.POST("/api/v1/auth/logout")),
    onSettled: () => qc.clear(),
  });
}
