/** Имя главного скрипта сборки (`/assets/main-<hash>.js`): у каждой выкладки своё. В dev — null. */
export function buildOf(html: string): string | null {
  return html.match(/\/assets\/main-[\w-]+\.js/)?.[0] ?? null;
}

/** Сборка, которую сейчас отдаёт сервер (не из кэша браузера); null — не узнать. */
export async function latestBuild(): Promise<string | null> {
  try {
    const res = await fetch("/app.html", { cache: "no-store" });
    return res.ok ? buildOf(await res.text()) : null;
  } catch {
    return null; // нет сети — проверим в следующий раз
  }
}
