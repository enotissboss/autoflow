import { createBrowserRouter, Navigate } from "react-router-dom";
import { AdminPage } from "../pages/AdminPage";
import { AutomationsPage } from "../pages/AutomationsPage";
import { BlockedPage } from "../pages/BlockedPage";
import { ExecutionsPage } from "../pages/ExecutionsPage";
import { GroupPage } from "../pages/GroupPage";
import { InvitePage } from "../pages/InvitePage";
import { LoginPage } from "../pages/LoginPage";
import { NotFoundPage } from "../pages/NotFoundPage";
import { PendingPage } from "../pages/PendingPage";
import { SettingsPage } from "../pages/SettingsPage";
import { RequireActive, RequireAdmin, RequireStatus } from "./guards";
import { Layout } from "./Layout";

// Редактор, экран запуска и подключения тянут React Flow и @rjsf — грузим их отдельными чанками.
export const router = createBrowserRouter(
  [
    // Обложка и Docs открыты всем и грузятся отдельно (framer-motion — только на обложке).
    { path: "/", lazy: () => import("../site/Landing").then((m) => ({ Component: m.Landing })) },
    { path: "/docs/*", lazy: () => import("../site/DocsPage").then((m) => ({ Component: m.DocsPage })) },
    {
      path: "/changelog",
      lazy: () => import("../site/ChangelogPage").then((m) => ({ Component: m.ChangelogPage })),
    },
    { path: "/login", element: <LoginPage /> },
    {
      element: <RequireStatus status="pending" />,
      children: [{ path: "/pending", element: <PendingPage /> }],
    },
    {
      element: <RequireStatus status="blocked" />,
      children: [{ path: "/blocked", element: <BlockedPage /> }],
    },
    {
      element: <RequireActive />,
      children: [
        {
          element: <Layout />,
          children: [
            { path: "/automations", element: <AutomationsPage /> },
            {
              path: "/automations/:id",
              lazy: () =>
                import("../pages/AutomationEditorPage").then((m) => ({ Component: m.AutomationEditorPage })),
            },
            { path: "/executions", element: <ExecutionsPage /> },
            { path: "/groups/:id", element: <GroupPage /> },
            { path: "/invite/:token", element: <InvitePage /> },
            {
              path: "/t/:token",
              lazy: () => import("../pages/TemplatePage").then((m) => ({ Component: m.TemplatePage })),
            },
            {
              path: "/executions/:id",
              lazy: () => import("../pages/ExecutionPage").then((m) => ({ Component: m.ExecutionPage })),
            },
            {
              path: "/credentials",
              lazy: () => import("../pages/CredentialsPage").then((m) => ({ Component: m.CredentialsPage })),
            },
            { path: "/settings", element: <SettingsPage /> },
            {
              element: <RequireAdmin />,
              children: [
                { path: "/admin", element: <AdminPage /> },
                // Старый адрес «Пользователи» — теперь раздел админки.
                { path: "/admin/users", element: <Navigate to="/admin" replace /> },
              ],
            },
            { path: "*", element: <NotFoundPage /> },
          ],
        },
      ],
    },
  ],
  {
    future: {
      v7_relativeSplatPath: true,
      v7_fetcherPersist: true,
      v7_normalizeFormMethod: true,
      v7_partialHydration: true,
      v7_skipActionErrorRevalidation: true,
    },
  },
);
