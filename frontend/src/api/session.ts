import { useEffect, useState } from "react";

/**
 * Вошёл ли человек — для кнопки «Открыть AutoFlow» на обложке и в Docs.
 * Отдельный тихий запрос к /auth/session: он всегда 200, гость — не ошибка (и без 401 в консоли).
 */
export function useSignedIn(): boolean {
  const [signedIn, setSignedIn] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    fetch("/api/v1/auth/session", { credentials: "include", signal: controller.signal })
      .then((r) => (r.ok ? r.json() : null))
      .then((body: { signed_in?: boolean } | null) => setSignedIn(!!body?.signed_in))
      .catch(() => undefined);
    return () => controller.abort();
  }, []);
  return signedIn;
}
