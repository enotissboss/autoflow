import { notifications } from "@mantine/notifications";
import { MutationCache, QueryCache, QueryClient } from "@tanstack/react-query";
import { isApiError, userMessage } from "../api/errors";
import { meKey } from "../api/queries/auth";

type Navigate = (to: string) => void;
let navigate: Navigate = (to) => window.location.assign(to);

/** Роутер регистрирует навигацию, чтобы глобальный обработчик мог перейти на /login без перезагрузки. */
export function setNavigate(fn: Navigate) {
  navigate = fn;
}

/**
 * Глобальная обработка ошибок (README, раздел 5):
 * 401 → /login; 403 → перезапросить me и показать экран по статусу;
 * 429 → «подождите»; 5xx и сеть → toast с request_id.
 * Остальные ошибки (404, 409, 422) показывает сам экран.
 */
export function handleGlobalError(error: unknown, qc: QueryClient, meta?: { silent?: boolean }) {
  if (!isApiError(error)) return;
  if (error.status === 401) {
    if (!window.location.pathname.startsWith("/login")) {
      qc.removeQueries({ queryKey: meKey });
      navigate("/login");
    }
    return;
  }
  if (error.status === 403) {
    qc.invalidateQueries({ queryKey: meKey });
    return;
  }
  if (meta?.silent) return;
  if (error.status === 429 || error.isServerError) {
    notifications.show({
      id: `api-error-${error.status}-${error.requestId ?? ""}`,
      color: error.status === 429 ? "yellow" : "red",
      title: error.status === 429 ? "Подождите" : "Ошибка",
      message: userMessage(error),
    });
  }
}

export function createQueryClient() {
  const qc: QueryClient = new QueryClient({
    queryCache: new QueryCache({
      onError: (error, query) => handleGlobalError(error, qc, query.meta as { silent?: boolean }),
    }),
    mutationCache: new MutationCache({
      onError: (error, _v, _c, mutation) =>
        handleGlobalError(error, qc, mutation.meta as { silent?: boolean }),
    }),
    defaultOptions: {
      queries: {
        retry: (count, e) => (isApiError(e) ? e.isServerError && e.status !== 0 && count < 1 : count < 1),
        refetchOnWindowFocus: false,
      },
    },
  });
  return qc;
}
