/**
 * Русские названия данных из выходов блоков: «message.from.first_name» → «👤 Имя отправителя».
 * Используются в чипах полей настроек и в списке «+ Данные из прошлых блоков».
 *
 * Порядок поиска: поле конкретного блока → общее поле → самый длинный известный префикс
 * (values.0.1 → «Строки таблицы › 0.1») → title из output_schema → сырой путь.
 */

export type FieldName = { icon: string; label: string };

type JsonSchema = {
  title?: string;
  properties?: Record<string, JsonSchema>;
  items?: JsonSchema;
};

const f = (icon: string, label: string): FieldName => ({ icon, label });

/** Поля, которые одинаково называются у всех блоков (Telegram-сообщение и его части). */
const COMMON: Record<string, FieldName> = {
  "message.text": f("💬", "Текст сообщения"),
  "message.message_id": f("🆔", "ID сообщения"),
  "message.date": f("🕒", "Время сообщения"),
  "message.chat.id": f("👥", "ID чата"),
  "message.chat.type": f("👥", "Тип чата"),
  "message.chat.title": f("👥", "Название чата"),
  "message.from.id": f("👤", "ID отправителя"),
  "message.from.username": f("👤", "Ник отправителя"),
  "message.from.first_name": f("👤", "Имя отправителя"),
  text: f("💬", "Текст сообщения"),
  message_id: f("🆔", "ID сообщения"),
  chat_id: f("👥", "ID чата"),
  date: f("🕒", "Время сообщения"),
  "from.id": f("👤", "ID отправителя"),
  "from.username": f("👤", "Ник отправителя"),
  "from.first_name": f("👤", "Имя отправителя"),
  has_photo: f("📷", "Есть ли фото"),
  "photo.file_id": f("📷", "Фото"),
  "photo.file_unique_id": f("📷", "Постоянный ID фото"),
  "photo.width": f("📷", "Ширина фото"),
  "photo.height": f("📷", "Высота фото"),
};

/** Поля, у которых в разных блоках разный смысл. Ключ — тип блока. */
const BY_BLOCK: Record<string, Record<string, FieldName>> = {
  "telegram.message_received": {
    text: f("💬", "Текст или подпись к фото"),
  },
  "telegram.wait_message": {
    received: f("✅", "Сообщение получено"),
    text: f("💬", "Текст ответа"),
    date: f("🕒", "Когда ответили"),
  },
  "telegram.wait_reaction": {
    received: f("✅", "Реакция получена"),
    emoji: f("😀", "Эмодзи реакции"),
    "user.id": f("👤", "ID поставившего реакцию"),
    "user.username": f("👤", "Ник поставившего реакцию"),
    "user.first_name": f("👤", "Имя поставившего реакцию"),
    message_id: f("🆔", "ID сообщения с реакцией"),
  },
  "telegram.send_message": {
    message_id: f("🆔", "ID отправленного сообщения"),
  },
  "telegram.send_photo": {
    message_id: f("🆔", "ID отправленного фото"),
  },
  "ai.ask": {
    text: f("✨", "Ответ ИИ"),
    model: f("🤖", "Модель ИИ"),
    tokens: f("🔢", "Потрачено токенов"),
    cost: f("💲", "Стоимость запроса, $"),
  },
  "condition.text_contains": {
    matched: f("🔀", "Текст найден"),
  },
  "google_sheets.append_row": {
    updated_range: f("📊", "Диапазон добавленной строки"),
  },
  "google_sheets.read_range": {
    values: f("📊", "Строки таблицы"),
    rows: f("📊", "Строки по заголовкам"),
    text: f("📋", "Таблица текстом"),
    row_count: f("🔢", "Сколько строк"),
  },
  "schedule.daily": {
    scheduled_at: f("⏰", "Время запуска по расписанию"),
    date: f("📅", "Дата запуска"),
    time: f("⏰", "Время запуска"),
    weekday: f("📅", "День недели"),
  },
};

/** Иконка блока по типу или по началу типа (telegram.*). */
const BLOCK_ICONS: Record<string, string> = {
  "telegram.message_received": "📨",
  "telegram.send_message": "✉️",
  "telegram.send_photo": "🖼️",
  "telegram.wait_message": "⏳",
  "telegram.wait_reaction": "👍",
  "ai.ask": "✨",
  "condition.text_contains": "🔀",
  "google_sheets.append_row": "📊",
  "google_sheets.read_range": "📊",
  "schedule.daily": "⏰",
  telegram: "✈️",
  google_sheets: "📊",
  condition: "🔀",
  schedule: "⏰",
  ai: "✨",
};

export function blockIcon(blockType: string): string {
  return BLOCK_ICONS[blockType] ?? BLOCK_ICONS[blockType.split(".")[0]] ?? "🧩";
}

/** Название из словаря без подстановок: есть ли у поля «человеческое» имя. */
export function knownFieldName(blockType: string, path: string): FieldName | undefined {
  return BY_BLOCK[blockType]?.[path] ?? COMMON[path];
}

/** title листа output_schema по пути (индексы массивов идут в items). */
function schemaTitle(schema: JsonSchema | undefined, parts: string[]): string | undefined {
  let cur = schema;
  for (const p of parts) {
    if (!cur) return undefined;
    cur = cur.properties?.[p] ?? (/^\d+$/.test(p) ? cur.items : undefined);
  }
  return cur?.title;
}

/** Русское название поля выхода блока. */
export function fieldName(blockType: string, path: string, outputSchema?: unknown): FieldName {
  const exact = knownFieldName(blockType, path);
  if (exact) return exact;
  const parts = path.split(".");
  for (let i = parts.length - 1; i > 0; i--) {
    const prefix = knownFieldName(blockType, parts.slice(0, i).join("."));
    if (prefix) return { icon: prefix.icon, label: `${prefix.label} › ${parts.slice(i).join(".")}` };
  }
  const title = schemaTitle(outputSchema as JsonSchema | undefined, parts);
  if (title) return f("🔹", title);
  return f("🔹", path);
}
