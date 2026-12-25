/** Список чатов триггера (chat_ids): ввод ID, чаты из прошлых запусков. Хранение — массив чисел. */

export type ParsedChat = { id: number } | { error: string };

const EXAMPLE = "например -1001234567890";

/** ID чата из того, что ввёл человек; ошибка — понятным текстом. */
export function parseChatId(input: string, existing: number[]): ParsedChat {
  const v = input.trim().replace(/\s+/g, "");
  if (!v) return { error: `Введите ID чата, ${EXAMPLE}` };
  if (/^-?\d+$/.test(v)) {
    const id = Number(v);
    if (id === 0 || !Number.isSafeInteger(id)) return { error: `Такого ID чата не бывает — ${EXAMPLE}` };
    if (existing.includes(id)) return { error: "Этот чат уже в списке" };
    return { id };
  }
  if (/^(@|https?:\/\/|t\.me\/)/i.test(v) || /^[A-Za-z_][A-Za-z0-9_]*$/.test(v))
    return {
      error: `Похоже на имя пользователя или канала, а не на ID чата. Нужно число, ${EXAMPLE}: бот узнаёт чат только по ID`,
    };
  return { error: `Нужно число, ${EXAMPLE}` };
}

export type KnownChat = { id: number; title: string };

/** Чат из данных триггера запуска: message.chat (или chat) с id и названием. */
export function chatFromPayload(payload: unknown): KnownChat | null {
  const p = payload as { message?: { chat?: unknown }; chat?: unknown } | null;
  const chat = (p?.message?.chat ?? p?.chat) as
    { id?: unknown; title?: unknown; username?: unknown; first_name?: unknown; type?: unknown } | undefined;
  if (!chat || typeof chat.id !== "number" || chat.id === 0) return null;
  const name = [chat.title, chat.username && `@${chat.username}`, chat.first_name].find(
    (s) => typeof s === "string" && s,
  ) as string | undefined;
  return { id: chat.id, title: name ?? (chat.type === "private" ? "личный чат" : "чат") };
}

/** Чаты из нескольких запусков без повторов, по порядку появления. */
export function uniqueChats(payloads: unknown[]): KnownChat[] {
  const out: KnownChat[] = [];
  for (const p of payloads) {
    const c = chatFromPayload(p);
    if (c && !out.some((o) => o.id === c.id)) out.push(c);
  }
  return out;
}
