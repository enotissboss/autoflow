import { Anchor, Button, Group } from "@mantine/core";
import { notifications } from "@mantine/notifications";
import { useEffect } from "react";
import { buildOf, latestBuild } from "../api/build";

/** Как часто спрашивать сервер о новой сборке, мс. */
const CHECK_MS = 5 * 60_000;
const NOTICE_ID = "new-version";

/**
 * Вкладка, открытая до выкладки, работает на старом коде (например, без нового мастера подключений).
 * Раз в 5 минут и при возврате на вкладку сверяем сборку с сервером; есть новая — предлагаем обновить.
 */
export function useNewVersionNotice() {
  useEffect(() => {
    const own = buildOf(document.documentElement.innerHTML);
    if (!own) return;
    let shown = false;
    const check = async () => {
      if (shown || document.visibilityState === "hidden") return;
      const latest = await latestBuild();
      if (!latest || latest === own) return;
      shown = true;
      notifications.show({
        id: NOTICE_ID,
        autoClose: false,
        title: "Вышла новая версия AutoFlow",
        message: (
          <Group gap="sm" mt={4}>
            <Button size="compact-sm" onClick={() => window.location.reload()}>
              Обновить страницу
            </Button>
            <Anchor href="/changelog" target="_blank" size="sm">
              Что нового
            </Anchor>
          </Group>
        ),
      });
    };
    const timer = window.setInterval(check, CHECK_MS);
    const onVisible = () => void check();
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, []);
}
