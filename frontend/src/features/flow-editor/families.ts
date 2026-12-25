import validator from "@rjsf/validator-ajv8";
import { getDefaultFormState, type RJSFSchema } from "@rjsf/utils";
import type { BlockDefinition } from "../../api/types";
import type { GroupId } from "./blockMeta";

/**
 * Семейства блоков (ТЗ «семейства блоков»): в палитре — один блок «Telegram», в его настройках —
 * «Что сделать». Каждое действие — существующий блок (`type`), поэтому схемы, executor и история
 * не меняются: смена действия меняет тип узла и переносит общие настройки (`switchAction`).
 * «По списку» (`each`) — тот же блок для каждого элемента списка, переключателем.
 */

export type FamilyAction = {
  /** Блок действия. */
  type: string;
  /** Подпись в «Что сделать». */
  title: string;
  /** Тот же блок «для каждого элемента списка». */
  each?: string;
};

export type Family = {
  id: string;
  title: string;
  group: GroupId;
  description: string;
  actions: FamilyAction[];
};

const a = (type: string, title: string, each?: string): FamilyAction => ({ type, title, each });

export const FAMILIES: Family[] = [
  {
    id: "time",
    title: "Запуск по времени",
    group: "start",
    description: "Запускает схему по расписанию или через равные промежутки.",
    actions: [a("schedule.daily", "В заданное время"), a("schedule.interval", "Каждые N минут или часов")],
  },
  {
    id: "telegram_event",
    title: "Событие в Telegram",
    group: "start",
    description: "Запускает схему, когда в чате пишут, ставят реакцию или нажимают кнопку.",
    actions: [
      a("telegram.message_received", "Пришло сообщение"),
      a("telegram.reaction_received", "Поставили реакцию"),
      a("telegram.button_pressed", "Нажали кнопку"),
    ],
  },
  {
    id: "telegram",
    title: "Telegram",
    group: "telegram",
    description: "Отправляет, меняет и читает сообщения, смотрит участников и звонит — от имени бота или аккаунта.",
    actions: [
      a("telegram.send_message", "Отправить сообщение", "telegram.send_each"),
      a("telegram.send_photo", "Отправить фото"),
      a("telegram.ask_buttons", "Задать вопрос с кнопками", "telegram.ask_each"),
      a("telegram.edit_message", "Изменить сообщение"),
      a("telegram.delete_message", "Удалить сообщение"),
      a("telegram.forward_message", "Переслать сообщение"),
      a("telegram.set_reaction", "Поставить реакцию"),
      a("telegram.read_history", "Прочитать сообщения чата за период"),
      a("telegram.get_message", "Прочитать сообщение по ID"),
      a("telegram.chat_members", "Получить участников чата"),
      a("telegram.call", "Позвонить (только прозвон)"),
    ],
  },
  {
    id: "wait",
    title: "Ждать",
    group: "wait",
    description: "Останавливает схему, пока не придёт ответ, реакция или не пройдёт время.",
    actions: [
      a("flow.pause", "Пауза"),
      a("telegram.wait_message", "Сообщение в Telegram"),
      a("telegram.wait_reaction", "Реакцию в Telegram"),
    ],
  },
  {
    id: "condition",
    title: "Условие",
    group: "conditions",
    description: "Проверяет данные и ведёт схему по ветке «Да» или «Нет».",
    actions: [
      a("condition.text", "Сравнить текст"),
      a("condition.number", "Сравнить число"),
      a("condition.boolean", "Да или нет"),
      a("condition.time", "Время и день"),
      a("condition.date_in_text", "Дата в тексте"),
      a("condition.message_content", "Что в сообщении"),
      a("condition.all_any", "Несколько условий сразу"),
    ],
  },
  {
    id: "sheets",
    title: "Google Таблица",
    group: "sheets",
    description: "Читает и меняет Google Таблицу.",
    actions: [
      a("google_sheets.read_range", "Прочитать диапазон"),
      a("google_sheets.find_row", "Найти строку"),
      a("google_sheets.append_row", "Добавить строку"),
      a("google_sheets.update_row", "Изменить строку"),
      a("google_sheets.write_cell", "Записать в ячейку"),
      a("google_sheets.delete_row", "Удалить строку"),
    ],
  },
  {
    id: "text",
    title: "Текст",
    group: "data",
    description: "Находит в тексте данные, делит и меняет текст, достаёт текст из PDF.",
    actions: [
      a("data.extract", "Найти в тексте"),
      a("data.split_text", "Разделить текст"),
      a("data.text_transform", "Изменить текст"),
      a("file.read_pdf", "Прочитать PDF"),
    ],
  },
  {
    id: "numbers",
    title: "Число и дата",
    group: "data",
    description: "Считает, работает с датами, выбирает случайное.",
    actions: [a("data.math", "Посчитать"), a("data.datetime", "Дата и время"), a("data.random", "Случайное")],
  },
  {
    id: "list",
    title: "Список",
    group: "data",
    description: "Фильтрует, ищет, сортирует и сравнивает строки списка, собирает из них текст.",
    actions: [
      a("transform.filter_list", "Отфильтровать"),
      a("list.find", "Найти строку"),
      a("list.sort", "Сортировать"),
      a("list.unique", "Без повторов"),
      a("list.aggregate", "Итог по списку"),
      a("list.compare", "Сравнить два списка"),
      a("list.changes", "Новое с прошлого запуска"),
      a("transform.format_list", "Собрать текст по списку"),
      a("data.find_keywords", "Найти по ключевым словам"),
      a("file.read_table", "Прочитать таблицу из файла"),
    ],
  },
  {
    id: "memory",
    title: "Память",
    group: "data",
    description: "Запоминает значения между запусками схемы и копит события в пачку.",
    actions: [
      a("data.remember", "Запомнить значение"),
      a("data.recall", "Взять значение"),
      a("store.seen", "Уже было?"),
      a("store.contains", "Есть в списке?"),
      a("store.list", "Список значений"),
      a("store.object", "Запись с полями"),
      a("data.batch_add", "Положить в пачку"),
      a("data.batch_take", "Забрать пачку"),
    ],
  },
  {
    id: "ai",
    title: "ИИ",
    group: "ai",
    description: "Отвечает на запрос, выбирает вариант, достаёт данные из текста, фото и видео.",
    actions: [
      a("ai.ask", "Спросить"),
      a("ai.classify", "Выбрать вариант"),
      a("ai.extract", "Достать данные из текста"),
      a("ai.read_photo", "Достать данные с фото"),
      a("ai.read_video", "Достать данные с видео или кружка"),
    ],
  },
  {
    id: "crypto",
    title: "Крипто",
    group: "crypto",
    description: "Балансы, переводы, транзакции и курсы в TRON, Ethereum и TON.",
    actions: [
      a("crypto.balance", "Баланс кошелька"),
      a("crypto.transfers", "Переводы кошелька"),
      a("crypto.transaction", "Транзакция по хэшу"),
      a("crypto.wallet_check", "Проверка кошелька"),
      a("crypto.rate", "Курс"),
      a("crypto.match_address", "Найти адрес по хвосту"),
      a("crypto.wait_transfer", "Ждать перевод"),
    ],
  },
  {
    id: "http",
    title: "HTTP-запрос",
    group: "web",
    description: "Запрос к любому сервису по API.",
    actions: [a("http.request", "Отправить запрос", "http.request_each")],
  },
  {
    id: "amocrm",
    title: "amoCRM",
    group: "crm",
    description: "Сделки, контакты, задачи и примечания amoCRM.",
    actions: [
      a("amocrm.create_lead", "Создать сделку"),
      a("amocrm.update_lead_status", "Сменить этап сделки"),
      a("amocrm.find_contact", "Найти контакт"),
      a("amocrm.add_note", "Добавить примечание"),
      a("amocrm.create_task", "Создать задачу"),
    ],
  },
  {
    id: "bitrix24",
    title: "Bitrix24",
    group: "crm",
    description: "Лиды, сделки, контакты и задачи Bitrix24.",
    actions: [
      a("bitrix24.create_lead", "Создать лид"),
      a("bitrix24.create_deal", "Создать сделку"),
      a("bitrix24.update_deal_stage", "Сменить стадию сделки"),
      a("bitrix24.find_contact", "Найти контакт"),
      a("bitrix24.add_comment", "Комментарий в карточку"),
      a("bitrix24.create_task", "Создать задачу"),
    ],
  },
  {
    id: "notion",
    title: "Notion",
    group: "crm",
    description: "Записи баз и страницы Notion.",
    actions: [
      a("notion.add_row", "Добавить запись"),
      a("notion.find_rows", "Найти записи"),
      a("notion.update_row", "Обновить запись"),
      a("notion.append_text", "Дописать текст на страницу"),
    ],
  },
  {
    id: "metrika",
    title: "Яндекс.Метрика",
    group: "crm",
    description: "Отчёты о визитах и источниках, офлайн-конверсии.",
    actions: [
      a("metrika.report", "Отчёт: визиты и источники"),
      a("metrika.offline_conversion", "Отправить офлайн-конверсию"),
    ],
  },
  {
    id: "jira",
    title: "Jira",
    group: "crm",
    description: "Карточки, комментарии и вложения Jira.",
    actions: [
      a("jira.search", "Найти карточки"),
      a("jira.comments", "Комментарии карточки"),
      a("jira.attachments", "Вложения карточки"),
    ],
  },
];

export type FamilyPlace = { family: Family; action: FamilyAction; each: boolean };

const PLACES = new Map<string, FamilyPlace>();
for (const family of FAMILIES)
  for (const action of family.actions) {
    PLACES.set(action.type, { family, action, each: false });
    if (action.each) PLACES.set(action.each, { family, action, each: true });
  }

/** Семейство блока и его действие; `each` — это вариант «по списку». */
export function familyOf(type: string): FamilyPlace | undefined {
  return PLACES.get(type);
}

/** Действия семейства, чьи блоки есть в каталоге (старый бекенд может не знать новых). */
export function availableActions(family: Family, has: (type: string) => boolean): FamilyAction[] {
  return family.actions.filter((x) => has(x.type));
}

type Properties = Record<string, { type?: unknown } | undefined>;

const propertiesOf = (def: BlockDefinition) =>
  ((def.settings_schema as { properties?: Properties }).properties ?? {}) as Properties;

/**
 * Настройки после смены действия: значения по умолчанию нового блока, а поля с тем же именем и типом
 * (бот, чат, текст, таблица) — из прежних настроек: пользователь не вводит их заново.
 */
export function carrySettings(
  from: BlockDefinition,
  settings: Record<string, unknown>,
  to: BlockDefinition,
): Record<string, unknown> {
  const before = propertiesOf(from);
  const after = propertiesOf(to);
  const kept: Record<string, unknown> = {};
  for (const [name, value] of Object.entries(settings)) {
    if (value === undefined || !(name in after)) continue;
    if (JSON.stringify(before[name]?.type) !== JSON.stringify(after[name]?.type)) continue;
    kept[name] = value;
  }
  return (getDefaultFormState(validator, to.settings_schema as RJSFSchema, kept) ?? kept) as Record<
    string,
    unknown
  >;
}

type PortRef = { id: string };
type EdgeLike = { source: string; sourceHandle?: string | null };

/**
 * Связи из узла после смены действия: выход с тем же id остаётся («Найдено», «Время вышло»); если и у
 * старого, и у нового блока выход один — связь переходит на него; остальные связи убираются.
 */
export function rewireEdges<E extends EdgeLike>(
  nodeId: string,
  edges: E[],
  before: PortRef[],
  after: PortRef[],
): E[] {
  const ids = new Set(after.map((p) => p.id));
  const single = before.length === 1 && after.length === 1 ? after[0].id : null;
  return edges.flatMap((e) => {
    if (e.source !== nodeId || ids.has(e.sourceHandle ?? "")) return [e];
    return single ? [{ ...e, sourceHandle: single }] : [];
  });
}

/** Блок нескольких проверок, в который превращается условие по «+ Добавить ещё условие». */
export const MULTI_CONDITION = "condition.all_any";

/** Операторы числа, которые есть у проверки «Несколько условий» (там они с префиксом num_). */
const NUMBER_CHECKS: Record<string, string> = { gt: "num_gt", lt: "num_lt", eq: "num_eq" };

/**
 * «+ Добавить ещё условие»: настройки «Несколько условий» из одного условия — его проверка первой,
 * вторая пустая, режим «все (и)». `null` — это условие так не перенести (число «между», «≥»).
 */
export function addConditionSettings(
  type: string,
  settings: Record<string, unknown>,
): Record<string, unknown> | null {
  const str = (v: unknown) => (typeof v === "string" ? v : "");
  let first: Record<string, string> | null = null;
  if (type === "condition.text")
    first = {
      value: str(settings.value),
      operator: str(settings.operator) || "contains",
      expected: str(settings.expected),
    };
  if (type === "condition.number") {
    const operator = NUMBER_CHECKS[str(settings.operator) || "gt"];
    if (operator) first = { value: str(settings.value), operator, expected: str(settings.number) };
  }
  if (!first) return null;
  return { mode: "all", checks: [first, { value: "", operator: "contains", expected: "" }] };
}
