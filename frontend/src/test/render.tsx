import { MantineProvider } from "@mantine/core";
import { ModalsProvider } from "@mantine/modals";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import type { ReactElement } from "react";
import { MemoryRouter } from "react-router-dom";

export function renderWithProviders(ui: ReactElement, { route = "/" } = {}) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <MantineProvider>
      <QueryClientProvider client={qc}>
        <ModalsProvider>
          <MemoryRouter initialEntries={[route]}>{ui}</MemoryRouter>
        </ModalsProvider>
      </QueryClientProvider>
    </MantineProvider>,
  );
}

/** Минимальный объект результата useQuery для подмены хуков в тестах. */
export function queryResult<T>(state: { data?: T; error?: unknown; isPending?: boolean }) {
  const isPending = state.isPending ?? false;
  const isError = !!state.error;
  return {
    data: state.data,
    error: state.error ?? null,
    isPending,
    isError,
    isSuccess: !isPending && !isError,
    isFetching: false,
    refetch: () => Promise.resolve(),
  };
}
