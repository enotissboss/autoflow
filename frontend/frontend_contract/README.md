# AutoFlow — frontend: стартовое ТЗ

Сайт, на котором пользователи (не программисты) собирают автоматизации из блоков в виде
блок-схемы. Схема сохраняется как JSON и уходит на бэкенд, а отдельный сервис (executor)
выполняет её: ловит сообщения в Telegram, пишет строки в Google-таблицы и т. д.

> **Изменения в v0.20.1 контракта:**
> - Удаление подключения очищает ссылки в черновиках и выключает затронутые автоматизации.
>   Опубликованные версии сохраняются; после выбора нового подключения требуется публикация.

> **Изменения в v0.20 контракта (несколько триггеров):**
> - В схеме от 1 до 10 триггеров; каждый запуск идёт от одного — остальные триггеры и их ветки пропускаются.
>   Шаблон после слияния веток берёт только данные, которые есть при любом из триггеров (`template.other_trigger`).
> - Шаблон по ссылке: `POST|GET|DELETE /automations/{id}/share` (`TemplateLink`), `GET /templates/{token}`
>   (`TemplatePreview`), `POST /templates/{token}/copy {group_id}`; страница сайта `/t/<token>`.
> - `GET /auth/session` — `{signed_in}` всегда 200 (обложка и Docs без 401 в консоли).
> - `GET /dashboard?group_id=` — сводка за 7 дней для главной (`Dashboard`).
> - `TestRunRequest.trigger_node_id` — с какого триггера тестовый запуск; `ExecutionDetail.trigger_node_id` — какой сработал.

> **Изменения в v0.19 контракта («Помощь ИИ»):**
> - `POST /automations/{id}/assistant` (multipart: message, credential_id, model, graph, files) → поток SSE
>   `delta` / `graph` (`AssistantProposal`) / `done` (`AssistantMessage`) / `error`.
> - `GET` / `DELETE /automations/{id}/assistant/history` — свой чат, 30 дней.
> - `AutomationSummary.owner_id` — колонка «Владелец»: у своих — фото из `/auth/me/avatar`.

> **Изменения в v0.18 контракта (ТЗ «удобство»):**
> - `AutomationSummary.owner_name`, `AutomationSummary.group_name` — колонка «Чья» в списке.
> - `GET /automations/recent?group_id=`, `POST /automations/{id}/opened` — «Недавние» на сервере (`RecentAutomation`).

> - Режим администратора: `POST /auth/admin-mode {on}`, `User.admin_mode`; без него админ — как все (чужое 404), в нём
>   «Личное» — все автоматизации (`?owner_kind=person|group`), чужое — как редактор, все группы (`Group.is_member`).
>   `/admin/*` — только в режиме.
> - Главный владелец: роль `superadmin`; `GET /admin/admins`, `POST /admin/users/{id}/role {admin}`,
>   `POST /admin/superadmin/offer {username}`, `POST /auth/superadmin/accept`, `User.superadmin_offer`.
> - `POST /credentials/{id}/transfer` — подарить ключ группе или человеку; `GET /credentials?automation_id=`.

> **Изменения в v0.17 контракта (многопользовательский режим):**
> - `DELETE /automations/{id}` удаляет насовсем: версии, запуски, ожидания, значения, расходы ИИ. Последний черновик,
>   имя и описание уходят в архив схем.
> - `GET /admin/archive`, `GET|DELETE /admin/archive/{archive_id}`, `POST /admin/archive/{archive_id}/restore` —
>   «Архив схем» для администратора: поиск, просмотр, удаление насовсем, возврат владельцу выключенной копией.
> - Группы: `/groups`, `/groups/{id}` (+ `/delete` с вводом названия), `/groups/{id}/members/{user_id}` (роль, исключить,
>   выйти, `/avatar`), `/groups/{id}/invites`, `/invites/{token}` и `/accept`, `/groups/{id}/transfer` и `/transfer/accept`.
>   Роли `GroupRole`: owner / editor / viewer. Чужая группа и её автоматизации — 404, роль ниже нужной — 403.
> - `AutomationSummary.group_id`, `AutomationSummary.my_role`; `AutomationCreate.group_id`; `?group_id=` в списках
>   автоматизаций и запусков (без него — личное пространство).

> - Подключения группы: `Credential.group_id`, `CredentialCreate.group_id` (только владелец группы), `?group_id=` в
>   `GET /credentials`. Видят все участники, «Проверить»/«Удалить»/расходы — только владелец (403).
>   `POST /groups/{id}/credential-requests` — «Попросить владельца».
> - `POST /automations/{id}/move` (личную в группу с заменой подключений), `POST /automations/{id}/copy` (копия в личное).
> - Авторы: `AutomationSummary.updated_by_name`, `activated_by_name`; `ExecutionSummary.started_by_name`.
> - `GET /groups/{id}/audit` — журнал; `POST /groups/{id}/appoint-owner` — администратор вместо заблокированного
>   владельца; `Group.owner_blocked`.

> - WebSocket `/api/v1/collab/{automation_id}` (не в OpenAPI) — только групповые автоматизации: присутствие, курсоры,
>   выделения, правка черновика на Yjs. JSON-сообщения: клиент → `aware` {cursor, selection, editing}, `sync` {sv},
>   `update` {u: base64 Yjs}, `ping`; сервер → `hello`, `peer`, `leave`, `sync` {u, sv}, `update` {u, by}, `role`,
>   `published`, `error` (readonly), `kick`. Наблюдатель не правит; роль перепроверяется сервером. Черновик пишет
>   сервер (не реже раза в 2 с); `PUT /draft` для групповых сайт не вызывает.

> **Изменения в v0.16 контракта:**
> - `BlockDefinition.port_options` — выходы из настроек узла: список `settings[setting]` даёт выходы `<prefix>1…`
>   с подписями из элементов, затем `extra`. Блоки: «Развилка», «ИИ: выбрать вариант», «Вопрос с кнопками».
> - Новые блоки этапов Б–Д ТЗ «блоки редактора» приходят в `GET /blocks` как обычно (контракт их не перечисляет).
>   Поле настроек с `x-hidden: true` (`wait_key`) заполняет executor — форма его не показывает.

> **Изменения в v0.15 контракта:**
> - `Graph.notes` — необязательные заметки на холсте `{id, text ≤ 2000, ui: {x, y, w?, h?}}`, до 100 штук.
>   Executor их не читает, публикации они не требуют; старые схемы без `notes` работают как раньше.

> **Изменения в v0.14 контракта:**
> - `GET /admin/system-check` → `SystemCheck` `{checked_at, ok, checks[]}`: подключения, executor, триггеры с ошибкой,
>   зависшие и упавшие за сутки запуски. Только администратор; всегда 200.

> **Изменения в v0.13 контракта:**
> - `POST /credentials/{id}/check-sheet` `{spreadsheet}` → `SheetCheckResult` `{ok, title?, message}`: открывает ли сервисный
>   аккаунт таблицу (ссылка или ID). Ошибки доступа — `ok: false` с текстом, не HTTP-ошибка.

> **Изменения в v0.12 контракта:**
> - `GET /credentials/{id}/info` → `CredentialInfo` `{type, checked_at, check_ok, check_message, details}`: живая проверка
>   и сведения типа (бот — username, first_name, can_join_groups, can_read_all_group_messages; Google — client_email,
>   project_id; OpenRouter — limit, limit_remaining, usage_monthly). Секрет не возвращается.
> - `GET /credentials/{id}/usages` → `CredentialUsage[]` `{automation_id, name, status}`.

> **Изменения в v0.11 контракта:**
> - `AutomationCreate`/`AutomationUpdate`: описание до 500 символов (было 2000); у `name` и `description` пробелы
>   по краям обрезаются, имя из одних пробелов — 422. `PATCH /automations/{id}` не трогает черновик и его `revision`.

> **Изменения в v0.10 контракта:**
> - `Node.title` — необязательное название блока от пользователя (до 100 символов, пусто — `null`). Только для показа:
>   редактор, история запусков, ошибки; executor его не использует. Старые схемы без `title` работают как раньше.

> **Изменения в v0.9 контракта:**
> - `GET /credentials/{id}/ai-spending` (`getAiSpending`) — расходы подключения OpenRouter: ключ (сегодня/неделя/месяц,
>   лимит, остаток), баланс аккаунта (если ключ его видит), «потрачено автоматизациями» за месяц — всего и по автоматизациям.
>   `?refresh=true` — «Обновить». Ключ не принят/OpenRouter недоступен — 200 с `key: null` и `error`.
> - `GET /ai/models` (`listAiModels`) — модели OpenRouter: id, имя, цена за 1M токенов, `image_input`.
> - Блок «Запрос к ИИ»: поле `model` — любая модель OpenRouter (проверяется только формат id), `x-widget: ai-model`.
>   Если задано фото, а модель не понимает изображения — показать предупреждение. Выход блока: `cost` ($).

> **Изменения в v0.8 контракта:**
> - Поле настроек с `x-widget: credential` может нести `x-credential-type` — тип подключения именно этого поля
>   (у «Запрос к ИИ»: ключ OpenRouter и бот Telegram для фото). Без него — `credential_type` блока.
> - Новый тип подключения `openrouter` («OpenRouter (ИИ)»): у каждого пользователя свой ключ.

> **Изменения в v0.7 контракта:**
> - `ExecutionStatus` и `StepStatus`: статус `waiting` (Р9) — запуск приостановлен блоком ожидания, шаг ждёт событие.
>   Показать «Ждёт», опрашивать запуск реже; фильтр истории по `waiting`.
> - Блоки `telegram.wait_message` («Ждать сообщение», выходы `received`/`timeout`) и `telegram.wait_reaction`
>   («Ждать реакцию», выходы `reaction`/`timeout`) — приходят из каталога блоков, формы строятся как обычно.

> **Изменения в v0.6 контракта:**
> - `AutomationSummary` / `Automation`: `trigger_error` и `trigger_error_at` (Р6) — почему не работает триггер
>   включённой автоматизации. Показать предупреждение в списке и в редакторе.
> - Блоки `schedule.daily` v2 (несколько времён в день) и `telegram.message_received` v2 (текст/фото, условие на текст).
>   Новые узлы — последняя версия блока; узлы старых версий работают со своей формой.

> **Изменения в v0.5 контракта:**
> - `GET /auth/me/avatar` — фото профиля из Telegram (image/jpeg) через сервер; 404, если фото нет.
>   Анимированные аватарки Bot API не отдаёт — приходит их кадр.
> - `GET /system/live` — лёгкая проверка «процесс жив» для docker; фронту не нужна.
> - `publish`: 409, если черновик сохранили из другой вкладки во время проверки; `activate`: 422, если подключение
>   из схемы версии удалено. Поиск автоматизаций: `%` и `_` — обычные символы.
> - Схема: не больше 200 узлов и 1000 связей, id узла — `[A-Za-z0-9_-]`. Тело запроса больше 1 МБ — 413 (`payload_too_large`).
> - `createCredential`: 409, если этот бот уже подключён (один бот — одно подключение во всём сервисе).

> **Изменения в v0.4 контракта:**
> - `GET /blocks` отдаётся настоящим бэкендом (этап 4). `settings_schema` и `output_schema` — без `$ref`/`$defs`.
>   У полей настроек расширения `x-widget: credential` (выбор подключения) и `x-template: true` (поле принимает
>   шаблоны `{{ node_id.path }}`). Каталог содержит все версии блоков: узлу старой версии нужна его форма.
> - Новый блок `schedule.daily` (триггер «По расписанию»: `time` ЧЧ:ММ, `timezone`, `weekdays` 1–7).
> - Автоматизации на настоящем бэкенде (этап 5): CRUD, `PUT /draft`, `publish`, `activate`/`deactivate`,
>   `GET /versions/{version}`, `test-run`. Ошибки схемы (422 у `saveDraft`, `publishDraft`, `testRun`) — `details`
>   с `loc` `["nodes", id, "settings", поле]`, `["edges", id]`, `["graph"]`; `testRun` ещё проверяет `trigger_payload`
>   по `output_schema` триггера: `loc` `["body", "trigger_payload", ...]`. `source=version` без `version` → 422.
>   `validate`, `GET /versions`, `restore` (x-release: later) пока не реализованы. `GET /executions/{id}` — этап 9:
>   до него опрос тестового запуска отвечает 404.
>  - Подключения на настоящем бэкенде (этап 6): `credential-types`, `GET/POST /credentials`, `DELETE`, `test`.
>   `createCredential` сразу проверяет секрет во внешнем сервисе: не принят → 422, сервис не ответил → **503**
>   (новый `code: service_unavailable`). `deleteCredential` → 409, если подключение есть в схеме (черновик или
>   работающая версия). `publishDraft`/`testRun` → 422 `["nodes", id, "settings", "credential_id"]`, если подключение
>   не найдено у владельца или не того типа. `PATCH /credentials` (x-release: later) пока не реализован.

> **Изменения в v0.3 контракта:**
> - Новая служебная ручка `GET /system/health` (тег `System`, без авторизации): 200 и `status: ok`,
>   если Postgres, Redis и RabbitMQ доступны, иначе 503 и `status: unavailable` с состоянием каждого подключения
>   (схемы `Health`, `HealthComponents`, `HealthStatus`). Фронту вызывать её не нужно.

> **Изменения в v0.2 контракта:**
> - Вход теперь через Telegram-бота: вместо формы логина кнопка «Войти через Telegram» (раздел 7.1).
> - У пользователя появился статус `pending` / `active` / `blocked`. Новый пользователь ждёт подтверждения администратора.
> - Новые ручки: `/auth/telegram/start`, `/auth/telegram/poll`, `/admin/users*`. `/auth/login` удалена.
> - Глобальная обработка **403** (раздел 5).
> - Ручки с `x-release: later` (`validate`, список версий, `restore`, `PATCH /credentials`) в первую версию не входят.

Бэкенд сейчас в разработке. Работать нужно **по контракту `openapi.yaml`** и mock-серверу,
который строится из этого контракта. Позже папка `..` целиком переносится в общий
репозиторий проекта, и mock заменяется настоящим бэкендом. Код при этом не меняется.

---

## 1. Что сделать сейчас

1. Создать у себя папку **`..`**. Это корень фронтового проекта, все файлы внутри неё.
2. Положить контракт в `frontend/contract/openapi.yaml`.
3. Поднять проект по структуре из раздела 3.
4. Сгенерировать типы из контракта и запустить mock (раздел 4).
5. Сделать экраны из раздела 6.

Сдаётся содержимое папки `..` **без** `node_modules/`, `dist/` и `.env`
(только `.env.example`), вместе с `package-lock.json`.

---

## 2. Стек

| Что | Чем | Зачем |
|---|---|---|
| Сборка | **Vite** + **React** + **TypeScript** (strict) | |
| Роутинг | React Router | |
| Запросы и кэш | **TanStack Query** | кэш, загрузка, ошибки, инвалидация после изменений |
| HTTP-клиент | **openapi-fetch** | типизированные вызовы по контракту |
| Типы API | **openapi-typescript** | генерация `schema.d.ts` из `openapi.yaml` |
| Редактор схем | **@xyflow/react** (React Flow) | холст, узлы, связи, порты |
| Формы настроек блоков | **@rjsf/core** + `@rjsf/validator-ajv8` | форма строится по JSON Schema из `GET /blocks` |
| Mock API | **@stoplight/prism-cli** | mock-сервер прямо из `openapi.yaml` |
| UI-кит | на твой выбор (MUI / Mantine / shadcn/ui) | |
| Линт | ESLint + Prettier | |
| Тесты | Vitest + Testing Library | API в тестах мокается |

Если хочешь заменить что-то из этого, сначала договорись с бэкендом. Обязательные пункты:
TypeScript, типы из контракта и формы настроек по JSON Schema.

---

## 3. Структура `..`

```
frontend/
├── contract/
│   └── openapi.yaml          ← контракт (временно; потом типы берутся с бэка)
├── nginx/
│   └── default.conf          ← раздача в проде (раздел 9)
├── public/
├── src/
│   ├── main.tsx              ← точка входа: QueryClientProvider, RouterProvider
│   ├── app/                  ← router.tsx, layout (шапка, меню), guard авторизации
│   ├── api/                  ← ЕДИНСТВЕННОЕ место связи с бэком
│   │   ├── schema.d.ts       ← СГЕНЕРИРОВАН, руками не правится
│   │   ├── client.ts         ← openapi-fetch клиент, разбор ошибок
│   │   ├── errors.ts         ← ApiError, fieldErrors(), сообщения для пользователя
│   │   ├── types.ts          ← короткие алиасы: type Automation = components["schemas"]["Automation"]
│   │   └── queries/          ← хуки по ресурсам
│   │       ├── auth.ts
│   │       ├── blocks.ts
│   │       ├── automations.ts
│   │       ├── executions.ts
│   │       └── credentials.ts
│   ├── pages/                ← экраны (= маршруты)
│   ├── features/
│   │   ├── flow-editor/      ← холст, палитра, узлы, конвертация React Flow ⇄ Graph
│   │   ├── block-settings/   ← форма настроек узла по settings_schema
│   │   ├── execution-view/   ← шаги запуска, подсветка узлов
│   │   └── credentials/
│   ├── components/           ← общий UI: ConfirmDialog, ErrorState, EmptyState, Loader, StatusBadge
│   ├── lib/                  ← утилиты (даты, форматирование)
│   └── config.ts             ← чтение import.meta.env в одном месте
├── .env.example
├── .dockerignore
├── Dockerfile
├── index.html
├── package.json
├── tsconfig.json
├── vite.config.ts
└── eslint.config.js
```

---

## 4. Запуск в разработке

`package.json`, скрипты:
```json
{
  "scripts": {
    "dev": "vite",
    "build": "tsc -b && vite build",
    "preview": "vite preview",
    "lint": "eslint .",
    "test": "vitest",
    "gen:api": "openapi-typescript contract/openapi.yaml -o src/api/schema.d.ts",
    "mock": "prism mock contract/openapi.yaml -p 4010"
  }
}
```

`vite.config.ts`:
```ts
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// API_TARGET: mock (Prism) по умолчанию; позже — http://localhost:5003 (настоящий бэк)
const target = process.env.API_TARGET ?? "http://localhost:4010";
const isMock = target.includes("4010");

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      "/api": {
        target,
        changeOrigin: true,
        // Prism проверяет авторизацию по cookie; в mock-режиме подставляем фиктивную сессию
        headers: isMock ? { cookie: "session=mock" } : undefined,
      },
    },
  },
});
```

Запуск в двух терминалах:
```bash
npm run gen:api   # после каждого изменения openapi.yaml
npm run mock      # mock API на :4010
npm run dev       # сайт на http://localhost:5173
```

Особенности Prism:
- на любой запрос он отдаёт пример (`example`) из контракта или генерирует данные по схеме;
- данные не сохраняются: «создал, а в списке нет» — это нормально;
- ошибки валидации запроса Prism отдаёт в своём формате (`application/problem+json`), а не в нашем `Error`;
- если у ответа несколько именованных примеров (`examples`), нужный выбирается заголовком
  `Prefer: example=<имя>`. Так проверяются все ветки входа и экраны статусов:
  ```bash
  curl -X POST localhost:4010/api/v1/auth/telegram/poll -H 'Content-Type: application/json' \
       -H 'Prefer: example=confirmed_pending' -d '{"token":"q8Zt3kPw0vYb1nR6sL2m"}'
  # примеры poll: waiting | confirmed_active | confirmed_pending | expired
  # примеры me:   active | admin | pending | blocked
  ```
  Удобно сделать в dev-режиме переключатель «mock-сценарий», который добавляет этот заголовок через
  `headers` в `vite.config.ts` или в клиенте при `import.meta.env.DEV`.

Если для работы редактора нужна «живая» логика (сохранение, реальные ответы на конкретные данные), можно поставить **MSW** с обработчиками на тех же типах. Пути и типы при этом остаются те же.

Когда бэкенд будет готов:
- `gen:api` → `openapi-typescript http://localhost:5003/api/openapi.json -o src/api/schema.d.ts`;
- `API_TARGET=http://localhost:5003 npm run dev`.

---

## 5. Правила работы с API (обязательные)

1. **Компоненты и страницы не вызывают `fetch` и `api.*` напрямую.** Всё идёт только через хуки
   из `src/api/queries/`. Когда на бэке меняется эндпоинт, правка будет в одном файле.
2. **Типы данных берутся только из `schema.d.ts`.** Интерфейсы для ответов бэка руками не пишутся.
   После `gen:api` TypeScript сам покажет места, которые сломались.
3. **Все URL относительные:** `/api/v1/...`. Адрес бэка фронт не знает: в dev запросы проксирует
   Vite, в проде nginx. Никаких `http://localhost:5003` в коде и `VITE_API_URL`.
4. **Ошибки.**
   - Все ответы с ошибкой приходят в формате `Error`: `{ code, message, request_id, details? }`.
   - `details[].loc` — путь к полю. Ошибку нужно показывать у этого поля.
   - Для остальных ошибок показывать `message` и `request_id`. Пользователь присылает `request_id` нам, и мы по нему находим запрос в логах.
5. **Бизнес-валидацию не дублировать.** Фронт проверяет только очевидное: обязательные поля, формат по
   JSON Schema. Источник истины — бэкенд.
6. **Секретов во фронте нет.** Всё из `VITE_*` вшивается в JS при сборке.
7. **Бизнес-логику конкретных процессов не хардкодить.** Блоки, их поля, выходы и тексты приходят из
   `GET /blocks`. Новый блок на бэке должен появиться в редакторе без изменений фронта.

Пример хука и клиента:
```ts
// src/api/client.ts
import createClient from "openapi-fetch";
import type { paths } from "./schema";
export const api = createClient<paths>({ baseUrl: "", credentials: "include" });
```
```ts
// src/api/queries/automations.ts
export function useAutomations(params: { limit?: number; offset?: number; status?: AutomationStatus; search?: string }) {
  return useQuery({
    queryKey: ["automations", params],
    queryFn: async () => unwrap(await api.GET("/api/v1/automations", { params: { query: params } })),
  });
}
// unwrap(): если есть error → throw new ApiError(response.status, error), иначе вернуть data
```

Глобально:
- **401** на любом запросе → редирект на `/login`;
- **403** (`code: forbidden`) → перезапросить `GET /auth/me` (инвалидировать `["me"]`) и показать экран по статусу.
  Это значит, что администратор заблокировал пользователя, или это не-админ на админской странице;
- **429** → «Слишком много попыток, подождите» (время в заголовке `Retry-After`);
- **5xx и сетевые ошибки** → toast «Что-то пошло не так. Код: {request_id}».

---

## 6. Экраны

Для каждого экрана с загрузкой данных нужны все состояния: **загрузка / пусто / ошибка / данные**.
Деструктивные действия делаются только после **подтверждения** (ConfirmDialog).

| Маршрут | Экран | Ручки | Что важно |
|---|---|---|---|
| `/login` | Вход через Telegram | `POST /auth/telegram/start`, `POST /auth/telegram/poll` | Подробно в разделе 7.1 |
| `/pending` | Заявка на рассмотрении | `GET /auth/me`, `POST /auth/logout` | «Администратор проверит заявку, бот входа сообщит о решении». Кнопка «Проверить снова» + автоопрос `me` раз в 15 с. Выход |
| `/blocked` | Доступ запрещён | `POST /auth/logout` | Текст и кнопка «Выйти» |
| (layout) | Шапка | `GET /auth/me`, `POST /auth/logout` | Имя и @username, выход. Для `admin` — пункт меню «Пользователи» со счётчиком заявок |
| `/admin/users` | Пользователи (только `admin`) | `GET /admin/users`, `POST …/approve`, `POST …/block` | Вкладки «Заявки» (`status=pending`, по умолчанию) / «Активные» / «Заблокированные», поиск. Кнопки «Одобрить» и «Отклонить / Заблокировать» (с подтверждением). Не-админу маршрут недоступен |
| `/automations` | Список автоматизаций | `GET /automations`, `POST /automations`, `POST …/activate` / `deactivate`, `DELETE …` | Поиск, фильтр по статусу, пагинация. Статус, версия, «есть неопубликованные изменения», последний запуск. Кнопка «Создать» (модалка: имя, описание) |
| `/automations/:id` | **Редактор схемы** | `GET /blocks`, `GET /automations/{id}`, `PUT …/draft`, `POST …/validate`, `POST …/publish`, `POST …/activate` / `deactivate`, `POST …/test-run`, `GET /credentials?type=` | Подробно в разделе 7 |
| `/automations/:id/versions` | Версии — **позже** | `GET …/versions`, `GET …/versions/{v}`, `POST …/versions/{v}/restore` | Не в первой версии. `GET …/versions/{v}` нужен уже сейчас — для экрана запуска |
| `/executions` | История запусков | `GET /executions` | Фильтры: автоматизация, статус, период. Статус цветом, длительность, ошибка |
| `/executions/:id` | Запуск | `GET /executions/{id}`, `GET …/versions/{v}` | Схема версии с подсветкой: зелёные узлы — успех, красный — ошибка, серые — не дошли. Список шагов: вход, выход, ошибка, попытки, длительность |
| `/credentials` | Подключения | `GET /credential-types`, `GET/POST /credentials`, `PATCH/DELETE /credentials/{id}`, `POST …/test` | Форма по `data_schema`. Секрет после сохранения не показывается: только «заменить». Удаление при 409 показывает, где используется |

---

## 7. Редактор схемы — подробно

**Формат.** Схема — это объект `Graph` (см. контракт и пример в `components.schemas.Graph`):
```json
{ "schema_version": 1,
  "nodes": [{ "id": "n1", "type": "telegram.message_received", "version": 1, "settings": {...}, "ui": {"x":120,"y":80} }],
  "edges": [{ "id": "e1", "source": "n1", "source_port": "default", "target": "n2" }] }
```

**Компоненты редактора:**
- **Палитра** слева: блоки из `GET /blocks`, сгруппированные по `category` (Триггеры, Условия, Действия). Перетаскиваются на холст.
- **Холст** (React Flow). Узел показывает `title`. Выходы узла = `ports` блока: у условия два выхода, «Да» и «Нет». Связь из выхода сохраняется как `edge.source_port = port.id`.
- **Панель настроек** справа: для выбранного узла форма по `settings_schema` (@rjsf).
  - Поле `credential_id` — выпадающий список из `GET /credentials?type={credential_type}` со ссылкой «Добавить подключение».
  - В строковых полях — кнопка «Вставить данные» со списком полей предыдущих узлов. Список строится по их `output_schema` и вставляет `{{ n1.message.text }}`.

**Сохранение черновика.**
- Автосохранение с debounce около 1–2 с после изменения: `PUT /draft { graph, base_revision }`.
- Ответ содержит новую `revision`, её нужно запомнить для следующего сохранения.
- **409** — схему изменили в другой вкладке. Показать «Схема была изменена. Обновить?» и не перезаписывать молча.
- Индикатор состояния: «Сохранено» / «Сохраняется…» / «Ошибка сохранения».

**Проверка и публикация.**
- «Проверить» → `POST /validate`, «Опубликовать» → `POST /publish`.
- Ошибки с `loc` вида `["nodes", "n3", "settings", "sheet"]`: узел `n3` подсвечивается красным, а при его выборе ошибка видна у поля `sheet`.
- Ошибки с `loc` `["edges", "e2"]` подсвечивают связь, `["graph"]` — общий баннер над холстом.

**Включение.**
- Переключатель «Включена» → `activate` / `deactivate`. Выключение — с подтверждением.
- Если `has_unpublished_changes`, рядом подсказка: «Есть неопубликованные изменения: работает версия N».

**Тестовый запуск.**
- Модалка с JSON-редактором `trigger_payload`, предзаполненным по `output_schema` триггера → `POST /test-run`.
- Затем опрос `GET /executions/{id}` раз в 1–2 с, пока статус `queued` / `running`.
- Результат показывается на холсте той же подсветкой, что в экране запуска.

**Генерация id.** `id` узлов и связей генерирует фронт и держит уникальными в пределах схемы: `n1`, `n2`… / `e1`, `e2`…. После удаления узла его id не переиспользуется, потому что на него могут ссылаться шаблоны.

---

## 8. Окружение

`.env.example`:
```
# Только публичные значения. Всё из VITE_* попадает в JS-бандл.
VITE_APP_TITLE=AutoFlow
```

---

## 9. Прод: Dockerfile и nginx

В проде фронт собирается в статику и раздаётся nginx'ом в том же контейнере.
nginx же проксирует `/api/` на бэкенд (имя сервиса `backend` в общем docker-compose).

`Dockerfile`:
```dockerfile
FROM node:22-alpine AS build
WORKDIR /app
COPY package*.json ./
RUN npm ci
COPY . .
RUN npm run build

FROM nginx:1.27-alpine
COPY nginx/default.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
```

`.dockerignore`:
```
node_modules
dist
.env
```

`nginx/default.conf`:
```nginx
server {
    listen 80;
    root /usr/share/nginx/html;
    client_max_body_size 10m;

    gzip on;
    gzip_types text/css application/javascript application/json image/svg+xml;

    location /api/ {
        proxy_pass http://backend:5003;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_read_timeout 60s;
    }

    location /assets/ {
        expires 1y;
        add_header Cache-Control "public, immutable";
    }

    location / {
        try_files $uri /index.html;
        add_header Cache-Control "no-cache";
    }
}
```

Локально проверить сборку без бэка можно так: `npm run build && npm run preview`.

---

## 10. Готово, когда

- [ ] `npm ci && npm run build` проходит без ошибок TypeScript.
- [ ] `npm run lint` чистый.
- [ ] Все экраны из раздела 6 работают на mock, с состояниями загрузки, пустоты и ошибки.
- [ ] Ни одного `fetch` вне `src/api/`, ни одного ручного интерфейса ответа бэка.
- [ ] В коде нет адресов бэка и секретов.
- [ ] Деструктивные действия с подтверждением.
- [ ] Редактор: добавление, удаление и соединение узлов, форма настроек по JSON Schema, автосохранение с `base_revision`, подсветка ошибок по `loc`.
- [ ] Тесты: формы (валидация, показ `details`), состояния экранов, конвертация React Flow ⇄ `Graph`.
- [ ] `Dockerfile`, `nginx/default.conf`, `.dockerignore`, `.env.example` на месте.

Вопросы по контракту задавать бэкенду. Если чего-то не хватает в `openapi.yaml`, контракт
меняется сначала там, и только потом в коде.
