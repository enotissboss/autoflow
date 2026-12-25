/**
 * Мастера подключений: короткие шаги по одному действию с прямыми ссылками.
 * Типы и поля секрета — из GET /credential-types; тип без мастера открывает обычную форму.
 */

export type GuideStep = {
  title: string;
  text?: string;
  link?: { label: string; href: string };
  /** Текст, который удобно скопировать (команда для BotFather). */
  copy?: string;
};

/** Поле мастера с несколькими полями (почта, API-ключ, amoCRM, Метрика). */
export type GuideField = {
  name: string;
  label: string;
  kind: "text" | "password" | "number" | "select";
  placeholder?: string;
  description?: string;
  options?: { value: string; label: string }[];
  /** Показывать, только когда другое поле равно одному из значений. */
  showIf?: Record<string, string[]>;
  default?: string;
  optional?: boolean;
};

export type CredentialGuide = {
  /** Поле секрета в data_schema типа (у мастера с полями — первое из них). */
  field: string;
  /** Что вставляет человек: токен, ключ, файл или несколько полей. */
  input: "password" | "file" | "fields";
  /** Поля для input: "fields". */
  fields?: GuideField[];
  inputLabel: string;
  inputPlaceholder?: string;
  defaultName: string;
  /** «Не выбран бот», «Подключить бота» — подсказки в блоке. */
  missing: string;
  connect: string;
  steps: GuideStep[];
  /** Совет после шагов (необязательный). */
  tip?: string;
};

export const GUIDES: Record<string, CredentialGuide> = {
  telegram_bot: {
    field: "token",
    input: "password",
    inputLabel: "Токен бота",
    inputPlaceholder: "123456789:AA…",
    defaultName: "Telegram-бот",
    missing: "Не выбран бот",
    connect: "Подключить бота",
    steps: [
      {
        title: "Откройте @BotFather в Telegram",
        text: "Это официальный бот Telegram, который создаёт других ботов.",
        link: { label: "Открыть @BotFather", href: "https://t.me/BotFather" },
      },
      { title: "Отправьте ему команду /newbot", copy: "/newbot" },
      {
        title: "Придумайте имя и адрес бота",
        text: "Имя — любое, его видят люди. Адрес должен заканчиваться на bot, например shop_helper_bot.",
      },
      {
        title: "Скопируйте токен",
        text: "BotFather пришлёт сообщение с токеном вида 123456789:AA… — скопируйте его целиком.",
      },
    ],
    tip: "Чтобы бот видел все сообщения в группе: @BotFather → /setprivacy → выберите бота → Disable. Для реакций сделайте бота администратором группы.",
  },
  openrouter: {
    field: "api_key",
    input: "password",
    inputLabel: "Ключ OpenRouter",
    inputPlaceholder: "sk-or-…",
    defaultName: "OpenRouter",
    missing: "Не выбран ключ OpenRouter",
    connect: "Добавить ключ OpenRouter",
    steps: [
      {
        title: "Войдите на OpenRouter",
        text: "Можно через Google-аккаунт.",
        link: { label: "Открыть openrouter.ai", href: "https://openrouter.ai/" },
      },
      {
        title: "Пополните баланс",
        text: "Запросы к ИИ оплачиваются с вашего счёта OpenRouter. Хватит нескольких долларов.",
        link: { label: "Открыть пополнение", href: "https://openrouter.ai/settings/credits" },
      },
      {
        title: "Создайте ключ",
        text: "Нажмите «Create API key». Лимит расходов можно задать сразу.",
        link: { label: "Открыть страницу ключей", href: "https://openrouter.ai/settings/keys" },
      },
      { title: "Скопируйте ключ", text: "Он начинается с sk-or- и показывается один раз." },
    ],
  },
  api_key: {
    field: "secret",
    input: "fields",
    inputLabel: "Данные ключа",
    defaultName: "API-ключ",
    missing: "Не выбран API-ключ",
    connect: "Добавить API-ключ",
    steps: [
      {
        title: "Найдите ключ в документации сервиса",
        text: "Обычно раздел «API», «Интеграции» или «Разработчикам». Там же написано, как его передавать: Authorization: Bearer, свой заголовок или параметр в адресе.",
      },
    ],
    fields: [
      {
        name: "auth",
        label: "Как передавать ключ",
        kind: "select",
        default: "bearer",
        options: [
          { value: "bearer", label: "Authorization: Bearer <ключ>" },
          { value: "header", label: "Свой заголовок" },
          { value: "query", label: "Параметр в адресе" },
          { value: "basic", label: "Логин и пароль (Basic)" },
        ],
      },
      {
        name: "name",
        label: "Имя заголовка или параметра",
        kind: "text",
        placeholder: "X-API-Key",
        showIf: { auth: ["header", "query"] },
        optional: true,
      },
      { name: "username", label: "Логин", kind: "text", showIf: { auth: ["basic"] }, optional: true },
      { name: "secret", label: "Ключ или пароль", kind: "password" },
      {
        name: "allowed_domain",
        label: "Домен сервиса",
        kind: "text",
        placeholder: "api.example.com",
        description: "Ключ уйдёт только на этот домен и его поддомены — даже если адрес в схеме поменяют.",
      },
      {
        name: "check_url",
        label: "Адрес для проверки (необязательно)",
        kind: "text",
        placeholder: "https://api.example.com/me",
        description: "Сделаем GET-запрос с ключом и проверим, что сервис ответил 2xx.",
        optional: true,
      },
    ],
  },
  email: {
    field: "address",
    input: "fields",
    inputLabel: "Данные почты",
    defaultName: "Почта",
    missing: "Не выбрана почта",
    connect: "Подключить почту",
    steps: [
      {
        title: "Включите доступ почтовых программ",
        text: "Яндекс: Настройки → Почтовые программы → «С сервера imap.yandex.ru по протоколу IMAP». Gmail: Настройки → Пересылка и POP/IMAP → Включить IMAP. В Mail.ru он уже включён.",
        link: { label: "Настройки Яндекс Почты", href: "https://mail.yandex.ru/#setup/client" },
      },
      {
        title: "Создайте пароль приложения",
        text: "Обычный пароль ящика не подойдёт. Яндекс: id.yandex.ru → Безопасность → Пароли приложений → «Почта». Mail.ru: Безопасность → Пароли для внешних приложений. Gmail: включите двухэтапную проверку → «Пароли приложений».",
        link: { label: "Пароли приложений Яндекса", href: "https://id.yandex.ru/security/app-passwords" },
      },
    ],
    fields: [
      {
        name: "provider",
        label: "Почтовый сервис",
        kind: "select",
        default: "yandex",
        options: [
          { value: "yandex", label: "Яндекс Почта" },
          { value: "mailru", label: "Mail.ru" },
          { value: "gmail", label: "Gmail" },
          { value: "custom", label: "Свой сервер" },
        ],
      },
      { name: "address", label: "Адрес почты", kind: "text", placeholder: "sales@example.ru" },
      { name: "password", label: "Пароль приложения", kind: "password" },
      { name: "sender_name", label: "Имя отправителя", kind: "text", placeholder: "Магазин «Торты»", optional: true },
      { name: "smtp_host", label: "Сервер отправки (SMTP)", kind: "text", placeholder: "smtp.example.ru", showIf: { provider: ["custom"] } },
      { name: "smtp_port", label: "Порт SMTP", kind: "number", default: "465", showIf: { provider: ["custom"] } },
      { name: "imap_host", label: "Сервер входящих (IMAP)", kind: "text", placeholder: "imap.example.ru", showIf: { provider: ["custom"] } },
      { name: "imap_port", label: "Порт IMAP", kind: "number", default: "993", showIf: { provider: ["custom"] } },
    ],
  },
  bitrix24: {
    field: "webhook_url",
    input: "password",
    inputLabel: "Адрес вебхука",
    inputPlaceholder: "https://портал.bitrix24.ru/rest/1/abc123…/",
    defaultName: "Bitrix24",
    missing: "Не выбран Bitrix24",
    connect: "Подключить Bitrix24",
    steps: [
      {
        title: "Откройте «Разработчикам» на портале",
        text: "Bitrix24 → «Разработчикам» (или Приложения → Разработчикам) → Другое → Входящий вебхук.",
      },
      { title: "Дайте права", text: "Отметьте CRM, Задачи и Пользователи (user) и нажмите «Сохранить»." },
      { title: "Скопируйте адрес вебхука", text: "Вида https://портал.bitrix24.ru/rest/1/abc…/ — целиком." },
    ],
  },
  notion: {
    field: "token",
    input: "password",
    inputLabel: "Токен интеграции",
    inputPlaceholder: "ntn_…",
    defaultName: "Notion",
    missing: "Не выбран Notion",
    connect: "Подключить Notion",
    steps: [
      {
        title: "Создайте интеграцию",
        text: "New integration → тип Internal → выберите рабочее пространство.",
        link: { label: "Открыть интеграции Notion", href: "https://www.notion.so/profile/integrations" },
      },
      { title: "Скопируйте токен", text: "Internal Integration Secret — начинается с ntn_." },
      {
        title: "Дайте доступ к базе",
        text: "Откройте базу → «…» вверху справа → Connections → добавьте интеграцию. Без этого Notion её не покажет.",
      },
    ],
  },
  amocrm: {
    field: "token",
    input: "fields",
    inputLabel: "Адрес и токен",
    defaultName: "amoCRM",
    missing: "Не выбран amoCRM",
    connect: "Подключить amoCRM",
    steps: [
      {
        title: "Создайте внешнюю интеграцию",
        text: "amoCRM → amoМаркет → «⋯» вверху справа → Создать интеграцию → Внешняя → разрешите доступ ко всему.",
      },
      {
        title: "Получите долгосрочный токен",
        text: "В интеграции → вкладка «Ключи и доступы» → «Долгосрочный токен» → выберите срок и скопируйте.",
      },
    ],
    fields: [
      { name: "account", label: "Адрес аккаунта", kind: "text", placeholder: "https://компания.amocrm.ru" },
      { name: "token", label: "Долгосрочный токен", kind: "password" },
    ],
  },
  yandex_metrika: {
    field: "token",
    input: "fields",
    inputLabel: "Токен и счётчик",
    defaultName: "Яндекс.Метрика",
    missing: "Не выбрана Метрика",
    connect: "Подключить Метрику",
    steps: [
      {
        title: "Создайте приложение Яндекс OAuth",
        text: "Платформа «Веб-сервисы», Redirect URI: https://oauth.yandex.ru/verification_code. Права Метрики: чтение и изменение параметров счётчиков.",
        link: { label: "Открыть oauth.yandex.ru", href: "https://oauth.yandex.ru/client/new" },
      },
      {
        title: "Получите токен",
        text: "Откройте https://oauth.yandex.ru/authorize?response_type=token&client_id=<ClientID приложения>, разрешите доступ и скопируйте токен.",
      },
      { title: "Найдите номер счётчика", text: "Метрика → список счётчиков: номер рядом с названием." },
    ],
    fields: [
      { name: "token", label: "OAuth-токен", kind: "password" },
      { name: "counter_id", label: "Номер счётчика", kind: "number", placeholder: "12345678" },
    ],
  },
  tronscan: {
    field: "api_key",
    input: "password",
    inputLabel: "API-ключ Tronscan",
    inputPlaceholder: "xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx",
    defaultName: "Tronscan",
    missing: "Не выбран ключ Tronscan",
    connect: "Подключить Tronscan",
    steps: [
      {
        title: "Войдите на Tronscan",
        text: "Нужен для адресов TRON (начинаются с T). Регистрация бесплатная.",
        link: { label: "Открыть tronscan.org", href: "https://tronscan.org/#/myaccount/apiKeys" },
      },
      { title: "Создайте ключ", text: "Профиль → API Keys → Create. Бесплатного ключа хватает на сотни кошельков в час." },
      { title: "Скопируйте ключ", text: "Целиком, без пробелов." },
    ],
  },
  etherscan: {
    field: "api_key",
    input: "password",
    inputLabel: "API-ключ Etherscan",
    inputPlaceholder: "ABCDEFGHIJKLMNOPQRSTUVWXYZ123456",
    defaultName: "Etherscan",
    missing: "Не выбран ключ Etherscan",
    connect: "Подключить Etherscan",
    steps: [
      {
        title: "Войдите на Etherscan",
        text: "Нужен для адресов Ethereum (начинаются с 0x). Адресам Bitcoin ключ не нужен.",
        link: { label: "Открыть etherscan.io", href: "https://etherscan.io/myapikey" },
      },
      { title: "Создайте ключ", text: "API Dashboard → Add → название любое." },
      { title: "Скопируйте ключ", text: "API Key Token — целиком." },
    ],
  },
  google_service_account: {
    field: "key_json",
    input: "file",
    inputLabel: "Файл ключа (.json)",
    defaultName: "Google",
    missing: "Не выбран Google-аккаунт",
    connect: "Подключить Google",
    steps: [
      {
        title: "Создайте проект в Google Cloud",
        text: "Название любое. Если проект уже есть — пропустите шаг.",
        link: { label: "Создать проект", href: "https://console.cloud.google.com/projectcreate" },
      },
      {
        title: "Включите Google Sheets API",
        text: "На странице нажмите «Включить» (Enable).",
        link: {
          label: "Открыть Google Sheets API",
          href: "https://console.cloud.google.com/apis/library/sheets.googleapis.com",
        },
      },
      {
        title: "Создайте сервисный аккаунт",
        text: "Имя любое, роли выбирать не нужно — нажмите «Готово».",
        link: {
          label: "Создать сервисный аккаунт",
          href: "https://console.cloud.google.com/iam-admin/serviceaccounts/create",
        },
      },
      {
        title: "Скачайте ключ",
        text: "Откройте созданный аккаунт → вкладка «Ключи» → «Добавить ключ» → «Создать новый» → JSON. Файл скачается.",
        link: {
          label: "Открыть сервисные аккаунты",
          href: "https://console.cloud.google.com/iam-admin/serviceaccounts",
        },
      },
    ],
  },
};

/** Ссылка, чтобы открыть таблицы и выдать доступ сервисному аккаунту. */
export const SHEETS_URL = "https://docs.google.com/spreadsheets/";

/** Результат проверки подключения по-человечески: «Бот @shop_bot найден». */
export type CheckResult = { ok: boolean; title: string; detail?: string; email?: string };

export function humanCheckResult(type: string, ok: boolean, message: string): CheckResult {
  if (!ok) return { ok, title: "Подключение не работает", detail: message };
  const rest = message.replace(/^Подключено:\s*/, "").trim();
  if (type === "telegram_bot" && rest.startsWith("@")) return { ok, title: `Бот ${rest} найден` };
  if (type === "google_service_account" && rest.includes("@"))
    return { ok, title: "Ключ Google принят", email: rest };
  if (type === "openrouter")
    return {
      ok,
      title: "Ключ OpenRouter работает",
      detail: rest.startsWith("осталось") ? `Баланс: ${rest}` : undefined,
    };
  return { ok, title: "Подключение работает", detail: rest || undefined };
}

/** Email сервисного аккаунта из файла ключа — проверка файла до отправки. */
export function parseServiceAccountKey(text: string): { email: string } | { error: string } {
  let key: unknown;
  try {
    key = JSON.parse(text);
  } catch {
    return { error: "Это не JSON-файл. Нужен файл ключа, который скачался из Google Cloud." };
  }
  const k = key as Record<string, unknown>;
  if (!k || typeof k !== "object" || k.type !== "service_account")
    return { error: "Это не ключ сервисного аккаунта. Скачайте ключ в формате JSON (шаг 4)." };
  if (typeof k.client_email !== "string" || typeof k.private_key !== "string")
    return { error: "В файле нет client_email или private_key — скачайте ключ заново." };
  return { email: k.client_email };
}

/** Имя бота из результата проверки: «Подключено: @shop_bot» → «@shop_bot». */
export function botUsername(message: string): string | null {
  return /@[A-Za-z0-9_]+/.exec(message)?.[0] ?? null;
}

/** Поле «telegram» в блоке принимает и бота, и аккаунт Telegram (юзербот). */
export const TELEGRAM_ANY = "telegram";

/** Типы подключений, которые можно выбрать в поле типа `type` (как на сервере). */
export function acceptedTypes(type: string | null | undefined): string[] {
  if (!type) return [];
  return type === TELEGRAM_ANY ? ["telegram_bot", "telegram_user"] : [type];
}

/** Подсказки в блоке, когда подключение не выбрано: «Не выбран бот», «Подключить бота». */
export function fieldHint(type: string | null | undefined): { missing: string; connect: string } | undefined {
  if (type === TELEGRAM_ANY) return { missing: "Не выбран бот или аккаунт", connect: "Подключить бота или аккаунт" };
  if (type === "telegram_user") return { missing: "Не выбран аккаунт", connect: "Подключить аккаунт" };
  return type ? GUIDES[type] : undefined;
}

/** Подпись подключения в списке блока, где можно выбрать и бота, и аккаунт. */
export function credentialLabel(c: { name: string; type: string }, fieldType: string | null): string {
  if (fieldType !== TELEGRAM_ANY) return c.name;
  return `${c.name} · ${c.type === "telegram_user" ? "аккаунт" : "бот"}`;
}
