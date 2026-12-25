import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { createBrowserRouter, RouterProvider } from "react-router-dom";

/**
 * Лёгкая точка входа обложки и Docs (site.html): без Mantine и кода приложения — для быстрой
 * загрузки на телефоне (ТЗ «удобство», п. 7, Lighthouse ≥ 90). Вход и приложение — обычными
 * переходами страницы (index.html → app.html на сервере).
 */
const router = createBrowserRouter([
  { path: "/", lazy: () => import("./Landing").then((m) => ({ Component: m.Landing })) },
  { path: "/docs/*", lazy: () => import("./DocsPage").then((m) => ({ Component: m.DocsPage })) },
  { path: "/changelog", lazy: () => import("./ChangelogPage").then((m) => ({ Component: m.ChangelogPage })) },
  {
    // Остальное — приложение: полная загрузка страницы.
    path: "*",
    loader: ({ request }) => {
      // Уже на этом адресе (сервер отдал сайт вместо приложения) — не перезагружаемся по кругу.
      if (new URL(request.url).pathname === window.location.pathname) return null;
      // Уходим в приложение: держим текущую страницу, пока браузер грузит новую (без мигания заглушки).
      window.location.assign(request.url);
      return new Promise<null>(() => undefined);
    },
    Component: () => (
      <p style={{ color: "#f3eedf", padding: 24, fontFamily: "system-ui" }}>
        Страница приложения. <a href="/automations">Открыть AutoFlow</a>
      </p>
    ),
  },
]);

function start() {
  createRoot(document.getElementById("root")!).render(
    <StrictMode>
      <RouterProvider router={router} />
    </StrictMode>,
  );
}

// Страница пришла готовой (пререндер): рисуем, когда загрузился её чанк, — без мигания пустотой.
if (router.state.initialized) start();
else {
  const stop = router.subscribe((state) => {
    if (!state.initialized) return;
    stop();
    start();
  });
}
