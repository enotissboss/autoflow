import "@mantine/core/styles.css";
import "@mantine/notifications/styles.css";
import "@xyflow/react/dist/style.css";
import "./styles.css";

import { ModalsProvider } from "@mantine/modals";
import { Notifications } from "@mantine/notifications";
import { QueryClientProvider } from "@tanstack/react-query";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { RouterProvider } from "react-router-dom";
import { MockScenarioPanel } from "./app/MockScenarioPanel";
import { createQueryClient, setNavigate } from "./app/queryClient";
import { AppThemeProvider } from "./app/AppTheme";
import { router } from "./app/router";
import { config } from "./config";
import { watchMobileViewport } from "./lib/mobileViewport";

document.title = config.appTitle;
watchMobileViewport();
const queryClient = createQueryClient();
setNavigate((to) => router.navigate(to, { replace: true }));

// Обложка и Docs приходят готовым HTML (пререндер). Рисуем, когда загрузился чанк страницы, —
// иначе React на миг заменит готовую страницу пустотой.
function whenRouteReady(start: () => void) {
  if (router.state.initialized) return start();
  const stop = router.subscribe((state) => {
    if (!state.initialized) return;
    stop();
    start();
  });
}

whenRouteReady(() =>
  createRoot(document.getElementById("root")!).render(
    <StrictMode>
      <AppThemeProvider>
        <QueryClientProvider client={queryClient}>
          <ModalsProvider
            labels={{ confirm: "OK", cancel: "Отмена" }}
            // Короткие подтверждения — по центру и на телефоне.
            modalProps={{ fullScreen: false, centered: true }}
          >
            <Notifications position="top-right" />
            <RouterProvider router={router} future={{ v7_startTransition: true }} />
            {config.isDev && <MockScenarioPanel />}
          </ModalsProvider>
        </QueryClientProvider>
      </AppThemeProvider>
    </StrictMode>,
  ),
);
