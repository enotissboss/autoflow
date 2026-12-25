import type { BlockDefinition } from "../../api/types";
import type { IconName } from "../../components/Icon";
import { parseTemplate } from "../data-chips/templateString";

/**
 * Вид блоков в редакторе (ТЗ «блоки редактора», этап А): группа палитры, короткое имя и форма
 * на холсте, синонимы для поиска и сводка настроек на блоке. Хранится на фронте; позже бекенд может
 * отдавать short_title / group / shape в GET /blocks — тогда они берутся оттуда (см. metaOf).
 */

export type GroupId =
  | "start"
  | "telegram"
  | "wait"
  | "conditions"
  | "sheets"
  | "web"
  | "crm"
  | "data"
  | "crypto"
  | "browser"
  | "ai"
  | "service";
export type Shape = "trigger" | "action" | "condition" | "wait" | "data" | "ai" | "stop" | "note";

export const GROUPS: { id: GroupId; title: string; icon: IconName }[] = [
  { id: "start", title: "Запуск", icon: "bolt" },
  { id: "telegram", title: "Telegram", icon: "send" },
  { id: "wait", title: "Ожидание", icon: "clock" },
  { id: "conditions", title: "Условия", icon: "branch" },
  { id: "sheets", title: "Google Таблицы", icon: "table" },
  { id: "web", title: "HTTP и почта", icon: "web" },
  { id: "crm", title: "CRM и сервисы", icon: "plug" },
  { id: "data", title: "Данные и математика", icon: "calc" },
  { id: "crypto", title: "Крипто", icon: "coin" },
  { id: "browser", title: "Сайты", icon: "globe" },
  { id: "ai", title: "ИИ", icon: "sparkle" },
  { id: "service", title: "Служебные", icon: "note" },
];

type Meta = { group: GroupId; short: string; shape: Shape; synonyms?: string[] };

const m = (group: GroupId, short: string, shape: Shape, synonyms: string[] = []): Meta => ({
  group,
  short,
  shape,
  synonyms,
});

/** Известные типы: текущие и запланированные в ТЗ (появятся в этапах Б–Д). */
const META: Record<string, Meta> = {
  "telegram.message_received": m("start", "Сообщение", "trigger", ["триггер", "входящее", "написали"]),
  "schedule.daily": m("start", "Расписание", "trigger", ["время", "каждый день", "крон"]),
  "schedule.interval": m("start", "Каждые N мин", "trigger", ["регулярно", "периодически", "интервал"]),
  "telegram.reaction_received": m("start", "Реакция", "trigger", ["эмодзи", "лайк"]),
  "telegram.button_pressed": m("start", "Кнопка", "trigger", ["нажатие", "callback"]),
  "flow.called": m("start", "Вызов из другой", "trigger", ["вызов", "по списку", "для каждого", "подпроцесс"]),

  "telegram.send_message": m("telegram", "Отправить", "action", ["написать", "ответить", "сообщение"]),
  "telegram.send_photo": m("telegram", "Фото", "action", ["картинка", "изображение"]),
  "telegram.edit_message": m("telegram", "Изменить", "action", ["редактировать", "поправить"]),
  "telegram.delete_message": m("telegram", "Удалить", "action", ["стереть", "убрать"]),
  "telegram.set_reaction": m("telegram", "Реакция", "action", ["эмодзи", "лайк", "отметить"]),
  "telegram.forward_message": m("telegram", "Переслать", "action", ["копировать", "переслать"]),
  "telegram.read_history": m("telegram", "История чата", "action", ["сообщения", "за период", "отчёты", "аккаунт"]),
  "telegram.ask_buttons": m("telegram", "Вопрос с кнопками", "action", ["кнопки", "меню", "выбор"]),
  "telegram.get_message": m("telegram", "Сообщение по ID", "action", ["ответ", "цепочка", "реплай", "аккаунт"]),
  "telegram.chat_members": m("telegram", "Участники чата", "action", ["группа", "сотрудники", "кто в чате", "аккаунт"]),
  "telegram.call": m("telegram", "Позвонить", "action", ["звонок", "прозвон", "разбудить", "дежурный", "аккаунт"]),

  "telegram.wait_message": m("wait", "Ждать ответ", "wait", ["ожидание", "ответ"]),
  "telegram.wait_reaction": m("wait", "Ждать реакцию", "wait", ["ожидание", "эмодзи"]),
  "flow.pause": m("wait", "Пауза", "wait", ["подождать", "задержка", "таймер"]),

  "condition.text": m("conditions", "Сравнить текст", "condition", ["если", "содержит", "равно", "проверка"]),
  "condition.text_contains": m("conditions", "Текст содержит", "condition", ["если", "содержит", "проверка"]),
  "condition.message_content": m("conditions", "Что в сообщении", "condition", ["если", "фото", "тип"]),
  "condition.date_in_text": m("conditions", "Дата в тексте", "condition", ["вчера", "сегодня", "дата", "отчёт"]),
  "condition.number": m("conditions", "Сравнить число", "condition", ["если", "больше", "меньше", "сумма"]),
  "condition.boolean": m("conditions", "Да или нет", "condition", ["если", "проверка", "флаг"]),
  "condition.time": m("conditions", "Время и день", "condition", ["если", "рабочее время", "выходные"]),
  "condition.all_any": m("conditions", "Несколько условий", "condition", ["если", "и", "или"]),
  "condition.switch": m("conditions", "Развилка", "condition", ["если", "варианты", "switch"]),

  "google_sheets.read_range": m("sheets", "Прочитать ячейки", "action", ["таблица", "диапазон", "чтение"]),
  "google_sheets.append_row": m("sheets", "Добавить строку", "action", ["таблица", "запись"]),
  "google_sheets.find_row": m("sheets", "Найти строку", "action", ["таблица", "поиск"]),
  "google_sheets.update_row": m("sheets", "Изменить строку", "action", ["таблица", "обновить"]),
  "google_sheets.write_cell": m("sheets", "Записать ячейку", "action", ["таблица", "ячейка"]),
  "google_sheets.delete_row": m("sheets", "Удалить строку", "action", ["таблица", "стереть"]),

  "data.math": m("data", "Посчитать", "data", ["сумма", "умножить", "процент", "математика"]),
  "data.text_transform": m("data", "Изменить текст", "data", ["заменить", "обрезать", "регистр"]),
  "data.split_text": m("data", "Разделить текст", "data", ["части", "разделитель"]),
  "data.extract": m("data", "Найти в тексте", "data", ["телефон", "email", "число", "ссылка"]),
  "data.find_keywords": m("data", "Ключевые слова", "data", ["отчёт", "контроль", "наборы слов", "найти"]),
  "data.datetime": m("data", "Дата и время", "data", ["сегодня", "завтра", "дата"]),
  "data.random": m("data", "Случайное", "data", ["рандом", "жребий"]),
  "data.remember": m("data", "Запомнить", "data", ["счётчик", "хранить", "переменная"]),
  "data.recall": m("data", "Взять значение", "data", ["счётчик", "переменная"]),
  "data.batch_add": m("data", "В пачку", "data", ["пачка", "копить", "сгруппировать", "одним сообщением"]),
  "data.batch_take": m("data", "Забрать пачку", "data", ["пачка", "сводка", "одним сообщением"]),
  "file.read_pdf": m("data", "Прочитать PDF", "data", ["pdf", "документ", "файл", "скан", "договор"]),
  "transform.filter_list": m("data", "Фильтр списка", "data", ["список", "отобрать", "фильтр", "меньше"]),
  "transform.format_list": m("data", "Текст по списку", "data", ["список", "строки", "сводка", "отчёт"]),

  "crypto.balance": m("crypto", "Баланс кошелька", "action", ["крипто", "usdt", "tron", "eth", "btc", "баланс"]),
  "crypto.transfers": m("crypto", "Переводы кошелька", "action", ["крипто", "движения", "транзакции", "usdt"]),
  "crypto.transaction": m("crypto", "Транзакция по хэшу", "action", ["крипто", "хэш", "tx", "проверить"]),
  "crypto.wallet_check": m("crypto", "Проверка кошелька", "action", ["крипто", "мультисиг", "блокировка", "tether"]),
  "crypto.wait_transfer": m("wait", "Ждать перевод", "wait", ["крипто", "оплата", "поступление", "usdt"]),

  "ai.ask": m("ai", "Спросить ИИ", "ai", ["нейросеть", "gpt", "модель"]),
  "ai.classify": m("ai", "ИИ разложит", "ai", ["нейросеть", "категория", "вариант"]),
  "ai.extract": m("ai", "ИИ достанет поля", "ai", ["нейросеть", "поля", "извлечь"]),
  "ai.read_video": m("ai", "Данные с видео", "ai", ["нейросеть", "кружок", "видео", "кадры"]),

  "flow.stop": m("service", "Стоп", "stop", ["завершить", "конец", "остановить"]),
  "flow.run_for_each": m("service", "Для каждого", "action", ["цикл", "по списку", "каждому", "запустить автоматизацию"]),

  "email.received": m("start", "Письмо", "trigger", ["почта", "email", "входящее", "imap"]),
  "http.request": m("web", "HTTP-запрос", "action", ["api", "вебхук", "запрос", "сервис", "curl"]),
  "browser.actions": m("browser", "Действия на сайте", "action", [
    "браузер",
    "сайт",
    "нажать",
    "кнопка",
    "форма",
    "скриншот",
    "проверить сайт",
    "playwright",
  ]),
  "email.send": m("web", "Отправить письмо", "action", ["почта", "email", "smtp", "написать"]),

  "bitrix24.create_lead": m("crm", "Bitrix24: лид", "action", ["битрикс", "crm", "заявка"]),
  "bitrix24.create_deal": m("crm", "Bitrix24: сделка", "action", ["битрикс", "crm", "продажа"]),
  "bitrix24.find_contact": m("crm", "Bitrix24: найти контакт", "action", ["битрикс", "crm", "поиск"]),
  "bitrix24.update_deal_stage": m("crm", "Bitrix24: стадия", "action", ["битрикс", "воронка", "этап"]),
  "bitrix24.add_comment": m("crm", "Bitrix24: комментарий", "action", ["битрикс", "лента"]),
  "bitrix24.create_task": m("crm", "Bitrix24: задача", "action", ["битрикс", "поручение"]),
  "amocrm.create_lead": m("crm", "amoCRM: сделка", "action", ["амо", "crm", "заявка"]),
  "amocrm.find_contact": m("crm", "amoCRM: найти контакт", "action", ["амо", "crm", "поиск"]),
  "amocrm.update_lead_status": m("crm", "amoCRM: этап", "action", ["амо", "воронка", "статус"]),
  "amocrm.add_note": m("crm", "amoCRM: примечание", "action", ["амо", "заметка"]),
  "amocrm.create_task": m("crm", "amoCRM: задача", "action", ["амо", "поручение"]),
  "notion.add_row": m("crm", "Notion: добавить", "action", ["ноушен", "база", "запись"]),
  "notion.find_rows": m("crm", "Notion: найти", "action", ["ноушен", "база", "поиск"]),
  "notion.update_row": m("crm", "Notion: обновить", "action", ["ноушен", "база", "изменить"]),
  "notion.append_text": m("crm", "Notion: дописать", "action", ["ноушен", "страница", "текст"]),
  "metrika.offline_conversion": m("crm", "Конверсия", "action", ["яндекс", "метрика", "цель", "директ"]),
  "metrika.report": m("crm", "Отчёт", "action", ["яндекс", "метрика", "визиты", "трафик", "источники"]),
};

/**
 * Блоки, чьё название не говорит точно, что они делают («Пачка: положить», «Уже было?»): в палитре у них
 * значок «i» и всплывающее описание, на холсте описание — в подсказке узла. Описание — из GET /blocks.
 */
const NEEDS_HINT = new Set([
  "flow.called",
  "flow.run_for_each",
  "telegram.ask_buttons",
  "telegram.get_message",
  "telegram.call",
  "telegram.read_history",
  "condition.boolean",
  "condition.all_any",
  "condition.switch",
  "condition.date_in_text",
  "condition.message_content",
  "condition.time",
  "data.extract",
  "data.find_keywords",
  "data.datetime",
  "data.random",
  "data.remember",
  "data.recall",
  "data.batch_add",
  "data.batch_take",
  "store.seen",
  "store.contains",
  "store.list",
  "store.object",
  "list.changes",
  "list.aggregate",
  "list.compare",
  "list.unique",
  "transform.format_list",
  "file.read_pdf",
  "ai.classify",
  "ai.extract",
  "ai.read_photo",
  "ai.read_video",
  "crypto.transfers",
  "crypto.wallet_check",
  "crypto.match_address",
  "browser.actions",
  "metrika.report",
  "metrika.offline_conversion",
]);

/** Описание для всплывающей подсказки; пусто — название блока говорит само за себя. */
export function hintOf(def: Pick<BlockDefinition, "type" | "description">): string {
  return NEEDS_HINT.has(def.type) ? (def.description ?? "").trim() : "";
}

/** Старые блоки: работают в старых схемах, но в палитре их нет (есть замена). */
export const HIDDEN_IN_PALETTE = new Set(["condition.text_contains"]);

/** Заметка на холсте — не блок графа, а пункт палитры «Служебные». */
export const NOTE_TYPE = "ui.note";

const SHAPE_BY_CATEGORY: Record<string, Shape> = {
  trigger: "trigger",
  condition: "condition",
  action: "action",
  transform: "data",
};

/** Группа по первой части типа, если блока нет в словаре. */
function groupOf(def: BlockDefinition): GroupId {
  if (def.category === "trigger") return "start";
  if (def.category === "condition") return "conditions";
  const prefix = def.type.split(".")[0];
  if (prefix === "telegram") return "telegram";
  if (prefix === "google_sheets") return "sheets";
  if (prefix === "http" || prefix === "email") return "web";
  if (["bitrix24", "amocrm", "notion", "metrika"].includes(prefix)) return "crm";
  if (prefix === "ai") return "ai";
  return "data";
}

export type BlockMeta = Meta & { title: string };

/** Вид блока: из GET /blocks (если бекенд отдаёт), из словаря, иначе по категории и типу. */
export function metaOf(def: BlockDefinition): BlockMeta {
  const fromApi = def as BlockDefinition & { short_title?: string; group?: GroupId; shape?: Shape };
  const known = META[def.type];
  return {
    group: fromApi.group ?? known?.group ?? groupOf(def),
    short: fromApi.short_title ?? known?.short ?? def.title,
    shape: fromApi.shape ?? known?.shape ?? SHAPE_BY_CATEGORY[def.category] ?? "action",
    synonyms: known?.synonyms ?? [],
    title: def.title,
  };
}

/** Совпадение для поиска: полное имя, короткое, описание, тип и синонимы. */
export function matchesQuery(def: BlockDefinition, q: string): boolean {
  if (!q) return true;
  const meta = metaOf(def);
  return [def.title, meta.short, def.description, def.type, ...(meta.synonyms ?? [])].some((s) =>
    s?.toLowerCase().includes(q),
  );
}

// ── Сводка настроек на блоке ──

/** Подпись чипа {{ n1.text }} по-русски («Текст сообщения»). */
export type ChipLabel = (nodeId: string, path: string) => string;

const MAX_SUMMARY = 48;

/** Строка с шаблонами — чипы словами, длинное — с многоточием. */
export function plain(value: unknown, chip: ChipLabel): string {
  if (typeof value !== "string") return "";
  const text = parseTemplate(value)
    .map((s) => (s.kind === "text" ? s.text : s.nodeId && s.path ? chip(s.nodeId, s.path) : s.raw))
    .join("")
    .replace(/\s+/g, " ")
    .trim();
  return cut(text);
}

export const cut = (text: string, max = MAX_SUMMARY) =>
  text.length > max ? `${text.slice(0, max - 1)}…` : text;

const q = (s: string) => (s ? `«${s}»` : "");
const join = (...parts: (string | false | undefined)[]) => parts.filter(Boolean).join(", ");
const minutes = (v: unknown) => (typeof v === "number" && v > 0 ? `до ${v} мин` : "");
const chatOf = (v: unknown, chip: ChipLabel) => {
  const s = plain(v, chip);
  return s ? `в ${s}` : "";
};

type Summary = (s: Record<string, unknown>, chip: ChipLabel) => string;

const DAYS = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"];

/** Дни недели [1..7] → «Пн–Пт», «Сб, Вс», пусто/все — «каждый день». */
export function daysText(days: unknown): string {
  if (!Array.isArray(days) || days.length === 0 || days.length === 7) return "каждый день";
  const sorted = [...new Set(days.filter((d): d is number => typeof d === "number"))].sort();
  const runs: string[] = [];
  for (let i = 0; i < sorted.length;) {
    let j = i;
    while (j + 1 < sorted.length && sorted[j + 1] === sorted[j] + 1) j++;
    runs.push(
      j - i >= 2
        ? `${DAYS[sorted[i] - 1]}–${DAYS[sorted[j] - 1]}`
        : sorted
            .slice(i, j + 1)
            .map((d) => DAYS[d - 1])
            .join(", "),
    );
    i = j + 1;
  }
  return runs.join(", ");
}

const TEXT_OPS: Record<string, string> = {
  contains: "содержит",
  equals: "равно",
  starts_with: "начинается с",
  ends_with: "заканчивается на",
  empty: "пусто",
  not_empty: "не пусто",
  one_of: "одно из",
};
const NUMBER_OPS: Record<string, string> = {
  gt: ">",
  gte: "≥",
  lt: "<",
  lte: "≤",
  eq: "=",
  between: "между",
};

const SUMMARIES: Record<string, Summary> = {
  "telegram.message_received": (s) => {
    const only = Array.isArray(s.chat_ids) ? s.chat_ids.length : 0;
    const except = Array.isArray(s.exclude_chat_ids) ? s.exclude_chat_ids.length : 0;
    return only ? `Из чатов: ${only}` : except ? `Из всех, кроме ${except}` : "Из всех чатов";
  },
  "schedule.daily": (s) => {
    const times = Array.isArray(s.times) ? (s.times as string[]) : typeof s.time === "string" ? [s.time] : [];
    return join(daysText(s.weekdays), times.join(" и "));
  },
  "telegram.send_message": (s, c) => join(chatOf(s.chat_id, c), plain(s.text, c)),
  "telegram.send_photo": (s, c) => join(chatOf(s.chat_id, c), plain(s.caption, c)),
  "telegram.wait_message": (s, c) =>
    join(plain(s.from_user_id, c) && "от автора", minutes(s.timeout_minutes)),
  "telegram.wait_reaction": (s) =>
    join(
      Array.isArray(s.emojis) && s.emojis.length ? (s.emojis as string[]).join(" ") : "любая",
      minutes(s.timeout_minutes),
    ),
  "condition.text_contains": (s, c) =>
    join(q(String(s.contains ?? "")), !s.case_sensitive && "без регистра") || plain(s.value, c),
  "condition.text": (s, c) => {
    const op = TEXT_OPS[String(s.operator)] ?? "";
    const needsValue = s.operator !== "empty" && s.operator !== "not_empty";
    const what = plain(s.value, c);
    return join(
      `${what ? `${what}: ` : ""}${op}${needsValue && s.expected ? ` ${q(plain(s.expected, c))}` : ""}`,
      needsValue && !s.case_sensitive && "без регистра",
    );
  },
  "condition.message_content": (s) =>
    (
      {
        text: "Только текст?",
        photo: "Есть фото?",
        photo_with_caption: "Фото с подписью?",
        video_note: "Кружок?",
        video: "Видео?",
        animation: "Гифка?",
        voice: "Голосовое?",
        document: "Файл?",
      } as Record<string, string>
    )[String(s.expected)] ?? "",
  "condition.number": (s, c) => {
    const op = NUMBER_OPS[String(s.operator)] ?? "";
    const range =
      s.operator === "between" ? `${plain(s.number, c)}–${plain(s.number_to, c)}` : plain(s.number, c);
    return `${plain(s.value, c) || "Число"} ${op} ${range}`;
  },
  "condition.boolean": (s, c) => (plain(s.value, c) ? `${plain(s.value, c)}?` : ""),
  "condition.time": (s) => `${daysText(s.weekdays)}, ${String(s.start ?? "")}–${String(s.end ?? "")}`,
  "google_sheets.read_range": (s, c) => plain(s.range, c),
  "google_sheets.append_row": (s) => {
    const n = Array.isArray(s.values) ? s.values.length : 0;
    return join(typeof s.sheet === "string" && s.sheet ? `лист ${q(s.sheet)}` : "", n ? `ячеек: ${n}` : "");
  },
  "condition.all_any": (s) => {
    const n = Array.isArray(s.checks) ? s.checks.length : 0;
    return n ? `${s.mode === "any" ? "Любое из" : "Все из"} ${n}` : "";
  },
  "google_sheets.find_row": (s, c) =>
    join(String(s.column ?? "") && `${String(s.column)} = ${plain(s.value, c) || "…"}`),
  "google_sheets.update_row": (s, c) => {
    const cols = Array.isArray(s.cells)
      ? (s.cells as string[]).map((x) => x.split("=")[0].trim()).filter(Boolean)
      : [];
    return join(plain(s.row_number, c) && `строка ${plain(s.row_number, c)}`, cols.join(", "));
  },
  "google_sheets.write_cell": (s, c) =>
    join(plain(s.address, c) && `${plain(s.address, c)} ← ${plain(s.value, c)}`),
  "google_sheets.delete_row": (s, c) => (plain(s.row_number, c) ? `строка ${plain(s.row_number, c)}` : ""),
  "data.math": (s, c) => {
    const ops: Record<string, string> = {
      add: "+",
      sub: "−",
      mul: "×",
      div: "÷",
      mod: "остаток",
      percent: "%",
    };
    const a = plain(s.a, c) || "A";
    const b = plain(s.b, c) || "B";
    const f = s.operation === "percent" ? `${b}% от ${a}` : `${a} ${ops[String(s.operation)] ?? "?"} ${b}`;
    return join(f, typeof s.digits === "number" && `до ${s.digits} знаков`);
  },
  "data.text_transform": (s, c) =>
    ({
      replace: `Заменить ${q(plain(s.find, c))} на ${q(plain(s.replace_with, c))}`,
      trim: "Убрать пробелы",
      upper: "ВЕРХНИЙ регистр",
      lower: "нижний регистр",
      capitalize: "С заглавной",
      first_n: `Первые ${String(s.length ?? "")} символов`,
    })[String(s.action)] ?? "",
  "data.split_text": (s) =>
    s.separator === "" ? "Разделить по строкам" : `Разделить по ${q(String(s.separator ?? ","))}`,
  "data.extract": (s) =>
    ({
      number: "Найти число",
      phone: "Найти телефон",
      email: "Найти email",
      url: "Найти ссылку",
      date: "Найти дату",
    })[String(s.kind)] ?? "",
  "data.datetime": (s, c) => {
    const units: Record<string, string> = { minutes: "мин", hours: "ч", days: "дн.", weeks: "нед." };
    const base = plain(s.date, c) || "Сейчас";
    if (s.action === "shift") {
      const n = plain(s.amount, c);
      return `${base} ${n.startsWith("-") ? "−" : "+"} ${n.replace(/^-/, "")} ${units[String(s.unit)] ?? ""}`;
    }
    if (s.action === "diff") return `Разница, ${units[String(s.unit)] ?? ""}`;
    return base;
  },
  "data.random": (s, c) =>
    s.mode === "choice"
      ? `Случайное из ${Array.isArray(s.options) ? s.options.length : 0}`
      : `Случайное ${plain(s.minimum, c)}–${plain(s.maximum, c)}`,
  "ai.extract": (s) => (Array.isArray(s.fields) ? (s.fields as string[]).filter(Boolean).join(", ") : ""),
  "flow.stop": (s, c) => join(s.status === "error" ? "С ошибкой" : "Успешно", plain(s.message, c)),
  "telegram.edit_message": (s, c) => plain(s.text, c),
  "telegram.delete_message": (s, c) => chatOf(s.chat_id, c),
  "telegram.set_reaction": (s) => (typeof s.emoji === "string" && s.emoji ? s.emoji : "убрать реакцию"),
  "telegram.forward_message": (s, c) => (plain(s.to_chat_id, c) ? `в ${plain(s.to_chat_id, c)}` : ""),
  "telegram.reaction_received": (s) =>
    Array.isArray(s.emojis) && s.emojis.length ? (s.emojis as string[]).join(" ") : "Любая реакция",
  "schedule.interval": (s) => {
    const every = `Каждые ${String(s.every ?? "")} ${s.unit === "hours" ? "ч" : "мин"}`;
    return join(every, !!s.work_hours_only && `${daysText(s.weekdays)} ${String(s.start)}–${String(s.end)}`);
  },
  "flow.pause": (s) =>
    s.mode === "until" ? `До ${String(s.until ?? "")}` : `Пауза ${String(s.minutes ?? "")} мин`,
  "condition.switch": (s, c) => {
    const n = (Array.isArray(s.cases) ? (s.cases as string[]).filter(Boolean) : []).length;
    return n
      ? `${plain(s.value, c) ? `${plain(s.value, c)}: ` : ""}${n} вариант${n === 1 ? "" : n < 5 ? "а" : "ов"}`
      : "";
  },
  "ai.classify": (s) => (Array.isArray(s.options) ? (s.options as string[]).filter(Boolean) : []).join(" / "),
  "telegram.ask_buttons": (s, c) =>
    join(
      plain(s.text, c),
      (Array.isArray(s.buttons) ? (s.buttons as string[]).filter(Boolean) : [])
        .map((b) => `[${b}]`)
        .join(" "),
    ),
  "telegram.button_pressed": (s) => {
    const b = Array.isArray(s.buttons) ? (s.buttons as string[]).filter(Boolean) : [];
    return b.length ? b.map((x) => `[${x}]`).join(" ") : "Любая кнопка";
  },
  "data.remember": (s, c) =>
    s.action === "add" ? `${plain(s.key, c)} + ${plain(s.value, c) || "1"}` : `Запомнить: ${plain(s.key, c)}`,
  "data.recall": (s, c) => (plain(s.key, c) ? `Взять: ${plain(s.key, c)}` : ""),
  "ai.ask": (s) => (typeof s.model === "string" ? (s.model.split("/").pop() ?? "") : ""),
  "transform.filter_list": (s, c) => join(plain(s.field, c), plain(s.operator, c)),
  "transform.format_list": (s, c) => plain(s.header, c) || plain(s.template, c),
  "crypto.balance": (s, c) => wallets(s, c),
  "browser.actions": (s, c) => browserSteps(s, c),
  "crypto.transfers": (s, c) =>
    join(wallets(s, c), s.period === "new" ? "новые с прошлого запуска" : `за ${s.minutes ?? 60} мин`),
  "crypto.transaction": (s, c) => plain(s.tx_hash, c),
  "crypto.wallet_check": (s, c) =>
    join(wallets(s, c), s.check === "usdt_blacklist" ? "блокировка USDT" : "мультисиг"),
  "jira.search": (s, c) => {
    // v1 и «Свой JQL» — сам запрос; конструктор — проект, статусы, период создания.
    if (s.mode === undefined || s.mode === "jql") return plain(s.jql, c);
    const statuses = Array.isArray(s.statuses) ? (s.statuses as string[]).filter(Boolean).join(", ") : "";
    return [plain(s.project, c), statuses, createdText(s)].filter(Boolean).join(" · ");
  },
  "telegram.read_history": (s, c) =>
    join(
      chatOf(s.chat, c),
      s.period === "since_last"
        ? "с прошлой проверки"
        : s.period === "range"
          ? "с даты по дату"
          : `за ${String(s.hours ?? 24)} ч`,
    ),
  "telegram.get_message": (s, c) =>
    join(chatOf(s.chat, c), plain(s.message_id, c) && `№ ${plain(s.message_id, c)}`, !!s.chain && "с цепочкой"),
  "telegram.chat_members": (s, c) => chatOf(s.chat, c),
  "telegram.call": (s, c) =>
    plain(s.person, c) ? `${plain(s.person, c)}, ${String(s.ring_seconds ?? 30)} с` : "",
  "flow.run_for_each": (s, c) => (plain(s.items, c) ? `По списку: ${plain(s.items, c)}` : ""),
  "data.batch_add": (s, c) =>
    join(plain(s.key, c) && `Пачка ${q(plain(s.key, c))}`, `окно ${String(s.window_minutes ?? 2)} мин`),
  "data.batch_take": (s, c) => (plain(s.key, c) ? `Пачка ${q(plain(s.key, c))}` : ""),
  "metrika.report": (s) =>
    join(
      typeof s.metrics === "string" ? s.metrics.split(",").map((x) => x.replace(/^ym:s:/, "")).join(", ") : "",
      ({ today: "сегодня", yesterday: "вчера", last_7: "7 дней", month: "этот месяц", range: "период" } as Record<
        string,
        string
      >)[String(s.period)],
    ),
  "file.read_pdf": (s) =>
    join(
      ({ telegram: "из Telegram", url: "по ссылке", jira: "из Jira" } as Record<string, string>)[String(s.source)],
      typeof s.pages_as_images === "number" && s.pages_as_images > 0 && `страниц картинками: ${s.pages_as_images}`,
    ),
  "ai.read_video": (s) => {
    const n = Array.isArray(s.fields) ? s.fields.length : 0;
    return join(n ? `полей: ${n}` : "", `кадров: ${String(s.frames ?? 4)}`);
  },
  "crypto.wait_transfer": (s, c) =>
    join(plain(s.amount, c) && `${plain(s.amount, c)} ${s.asset ?? ""}`, minutes(s.timeout_minutes)),
};

const CREATED: Record<string, string> = {
  today: "сегодня",
  yesterday: "вчера",
  week: "эта неделя",
  month: "этот месяц",
  range: "период",
};

/** Период создания конструктора Jira: «за 1 дн.», «сегодня». */
function createdText(s: Record<string, unknown>): string {
  if (s.created !== "last") return CREATED[String(s.created)] ?? "";
  return `за ${String(s.created_n ?? 1)} ${s.created_unit === "h" ? "ч" : "дн."}`;
}

/** Шаги «Действий на сайте» одной строкой: example.com → «Войти» → вписать → 5 с → снимок. */
function browserSteps(s: Record<string, unknown>, chip: ChipLabel): string {
  const steps = Array.isArray(s.steps) ? (s.steps as Record<string, unknown>[]) : [];
  return steps
    .map((step) => {
      switch (step.kind) {
        case "open":
          return plain(step.url, chip).replace(/^https?:\/\/(www\.)?/, "").replace(/\/$/, "") || "адрес";
        case "click":
          return q(plain(step.text, chip));
        case "type":
          return "вписать";
        case "wait":
          return `${String(step.seconds ?? "")} с`;
        case "screenshot":
          return "снимок";
        default:
          return "";
      }
    })
    .filter(Boolean)
    .join(" → ");
}

/** Кошельки блока «Крипто»: адрес или «из таблицы». */
function wallets(s: Record<string, unknown>, chip: ChipLabel): string {
  return plain(s.rows, chip) ? "кошельки из таблицы" : cut(plain(s.address, chip));
}

/** Сводка настроек для строки под именем блока; пусто — блок ещё не настроен. */
export function summaryOf(type: string, settings: Record<string, unknown>, chip: ChipLabel): string {
  const fn = SUMMARIES[type];
  if (!fn) return "";
  try {
    return cut(fn(settings, chip));
  } catch {
    return "";
  }
}

/** Регистрирует сводку блока нового этапа рядом с его кодом (этапы Б–Д). */
export function defineSummary(type: string, fn: Summary) {
  SUMMARIES[type] = fn;
}
