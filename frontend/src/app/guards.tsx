import { Navigate, Outlet, useLocation } from "react-router-dom";
import { isApiError } from "../api/errors";
import { useMe } from "../api/queries/auth";
import { ErrorState } from "../components/ErrorState";
import { Loader } from "../components/Loader";
import { Center } from "@mantine/core";
import { useAdminMode } from "./adminMode";
import { pathForUser } from "./paths";

/** Пускает в приложение только active-пользователя; остальных отправляет на экран по статусу. */
export function RequireActive() {
  const me = useMe();
  const location = useLocation();
  if (me.isPending) return <Loader fullScreen />;
  if (me.isError) {
    if (isApiError(me.error) && me.error.status === 401)
      return <Navigate to="/login" replace state={{ from: location }} />;
    return (
      <Center h="100vh" p="md">
        <ErrorState error={me.error} onRetry={() => me.refetch()} />
      </Center>
    );
  }
  if (me.data.status !== "active") return <Navigate to={pathForUser(me.data)} replace />;
  return <Outlet />;
}

/** Экраны /pending и /blocked: если статус уже другой — уводим на нужный экран. */
export function RequireStatus({ status }: { status: "pending" | "blocked" }) {
  const me = useMe();
  if (me.isPending) return <Loader fullScreen />;
  if (me.isError && isApiError(me.error) && me.error.status === 401) return <Navigate to="/login" replace />;
  if (me.data && me.data.status !== status) return <Navigate to={pathForUser(me.data)} replace />;
  return <Outlet />;
}

export function RequireAdmin() {
  const { on } = useAdminMode();
  // «Админка» — только во включённом режиме администратора (ТЗ «удобство», п. 2).
  if (!on) return <Navigate to="/automations" replace />;
  return <Outlet />;
}
