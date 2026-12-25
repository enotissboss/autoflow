import type { UseQueryResult } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { EmptyState } from "./EmptyState";
import { ErrorState } from "./ErrorState";
import { Loader } from "./Loader";

type Props<T> = {
  query: UseQueryResult<T>;
  isEmpty?: (data: T) => boolean;
  empty?: ReactNode;
  children: (data: T) => ReactNode;
};

/** Четыре состояния экрана: загрузка / ошибка / пусто / данные. */
export function QueryState<T>({ query, isEmpty, empty, children }: Props<T>) {
  if (query.isPending) return <Loader />;
  if (query.isError) return <ErrorState error={query.error} onRetry={() => query.refetch()} />;
  if (isEmpty?.(query.data)) return <>{empty ?? <EmptyState title="Пока пусто" />}</>;
  return <>{children(query.data)}</>;
}
