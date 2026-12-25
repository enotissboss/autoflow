// Только для разработки на Prism: выбор именованного примера / кода ответа через заголовок Prefer.
// В production-сборке не используется (подключается в client.ts только при import.meta.env.DEV).

export type MockScenario = {
  me: "" | "active" | "admin" | "pending" | "blocked" | "401";
  poll: "" | "waiting" | "confirmed_active" | "confirmed_pending" | "expired";
  /** Код ответа для чтения (GET), кроме входа и счётчика заявок в шапке. */
  read: "" | "403" | "404" | "429";
  /** Код ответа для изменений (POST/PUT/PATCH/DELETE). */
  write: "" | "403" | "404" | "409" | "422" | "429";
};

const KEY = "autocontrol.mockScenario";
export const emptyScenario: MockScenario = { me: "", poll: "", read: "", write: "" };

export function readScenario(): MockScenario {
  try {
    return { ...emptyScenario, ...JSON.parse(localStorage.getItem(KEY) || "{}") };
  } catch {
    return emptyScenario;
  }
}

export function writeScenario(s: MockScenario) {
  try {
    localStorage.setItem(KEY, JSON.stringify(s));
  } catch {
    /* приватный режим — не страшно */
  }
}

export function preferHeader(url: string, method: string, s: MockScenario): string | null {
  const path = new URL(url, "http://x").pathname;
  if (path === "/api/v1/auth/me") {
    if (s.me === "401") return "code=401";
    return s.me ? `example=${s.me}` : null;
  }
  if (path === "/api/v1/auth/telegram/poll") return s.poll ? `example=${s.poll}` : null;
  if (path.startsWith("/api/v1/auth/")) return null;
  if (method === "GET") {
    if (path === "/api/v1/admin/users" && new URL(url, "http://x").searchParams.get("limit") === "1")
      return null;
    return s.read ? `code=${s.read}` : null;
  }
  return s.write ? `code=${s.write}` : null;
}
