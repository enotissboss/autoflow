/**
 * Ссылка, которая открывает бота сразу в приложении Telegram: ``tg://resolve?domain=…&start=…``.
 *
 * Ссылка ``t.me/…`` открывает лишнюю вкладку «Launch @bot»; ``tg://`` браузер отдаёт приложению,
 * страница остаётся на месте. Не ссылка на бота — ``null`` (тогда остаётся обычная ссылка).
 */
export function telegramAppLink(link: string): string | null {
  let url: URL;
  try {
    url = new URL(link);
  } catch {
    return null;
  }
  if (url.hostname !== "t.me" && url.hostname !== "telegram.me") return null;
  const domain = url.pathname.replace(/^\/+|\/+$/g, "");
  if (!/^[A-Za-z0-9_]{4,}$/.test(domain)) return null;
  const params = new URLSearchParams({ domain });
  const start = url.searchParams.get("start");
  if (start) params.set("start", start);
  return `tg://resolve?${params.toString()}`;
}
