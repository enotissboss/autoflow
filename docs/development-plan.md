# План разработки AutoFlow

> Этапы разработки, их статусы и открытые вопросы. Правила работы с проектом — в [`CLAUDE.md`](../CLAUDE.md).
> ИИ-ассистент читает этот файл перед любой задачей разработки (новый код, этап или его часть) и сверяет задачу
> с этапом: зависимости этапа выполнены, работа не захватывает следующие этапы (`CLAUDE.md` §9).
>
> **Цель — MVP:** несколько пользователей и много автоматизаций работают одновременно; триггеры по времени (несколько раз
> в день) и по сообщению (текст или фото); действия бота — отправить сообщение или фото, дождаться сообщения, дождаться
> реакции; чтение и запись Google Таблиц (ключ сервисного аккаунта — у пользователя); запросы к OpenRouter (ключ проекта).

---

## Этапы

Статусы: ✅ готово · 🔄 в работе · ⏳ не начато. Этапы идут по порядку; параллельно можно делать то, что не зависит друг от друга
(указано в «Зависит от»). Фронтенд работает по контракту на mock и переключается на настоящий бэк после этапов 3, 5, 6, 9, 10.
«Осталось» у готового этапа — хвосты, которые не мешают критерию «Готово, когда».

Сверено с кодом: 2026-10-21. План до MVP согласован: 2026-10-22.

### Этап 0. Каркас и окружение — ✅
**Зависит от:** —
**Где:** корень репозитория, `backend`, `core/container.py`, `infrastructure/connectors/rabbitmq.py`, `executor.py`, `lifespan.py`, `main.py`.
**Сделано:** структура пакетов; три DI-контейнера; `create_broker`; инициализация executor; lifespan без бота;
docker-compose с инфраструктурой; Dockerfile, `.dockerignore`; `.gitignore`, `.gitattributes`; pre-commit;
`/api/v1/system/health`; `.env.example`; `pyyaml` в зависимостях; первый пуш (каркас в `origin/main`).
**Готово, когда:** чистый клон → `docker compose up -d` → API отвечает на health, executor стартует.

### Этап 1. Каркас API — ✅
**Зависит от:** 0
**Где:** `core/settings.py`, `infrastructure/middlewares/`, `core/models/base/logger_api_route.py`, `application/models/api/common.py`, `application/endpoints/`.
**Что:**
- `settings.py`: убрать секции из чужого шаблона (`TELEGRAM`, `GOOGLE_SHEETS`), собирать DSN после подстановки умолчаний; добавить секции `AUTH`, `AUTH_BOT`, `EXECUTOR`, `CREDENTIALS_KEY`.
- Единый формат ошибок `Error` (имя схемы из контракта), обработчик `RequestValidationError`, `request_id` во всех ошибках.
- Маскирование секретов в логах запросов (заголовки `authorization`, `cookie`, поля `password`, `token`, `data`), обрезка больших тел.
- Health с проверкой Postgres, Redis, RabbitMQ (503 при недоступности); `/metrics` убрать из OpenAPI.
- Замена `dishka.integrations.faststream` на пакет `dishka-faststream`.
**Готово, когда:** ошибки любого типа приходят в формате `Error`; в логах нет секретов; health показывает состояние подключений.
**Осталось:** —

### Этап 2. База данных и миграции — ✅
**Зависит от:** 1
**Где:** `backend/migrations`, `application/models/db/`, `application/repositories/postgresql/`, сервис `migrate` в compose.
**Что:**
- Решить до начала: нужны ли приостанавливаемые запуски (ожидание реакции/времени); мягкое удаление; срок хранения истории.
- Миграции yoyo: `users`, `automations`, `automation_versions`, `credentials`, `executions`, `execution_steps` (поля и индексы — в плане этапа).
- Репозитории (классы, DI, `Scope.REQUEST`): `UserRepository`, `AutomationRepository` (черновик с `expected_revision`, версии, активные), `CredentialRepository`, `ExecutionRepository`.
- Разобрать обработку ошибок драйвера: сейчас ловится `psycopg2`, а пул — asyncpg; убрать `aiopg`.
**Готово, когда:** `docker compose up` создаёт схему; миграции откатываются; репозитории работают на локальной БД.
**Решено:** приостанавливаемые запуски — входят в MVP (Р7, этап 10; статус `waiting` уже есть в `executions`);
мягкое удаление — `deleted_at` у `automations` и `credentials`; история запусков — 30 дней (очистка — этап 13).
**Осталось:** `psycopg2-binary` и `aiopg` в коде не используются, но `psycopg2-binary` всё ещё в `pyproject.toml` —
удалить через `uv remove` (по согласованию, раздел 2 `CLAUDE.md`).

### Этап 3. Авторизация через бота входа — ✅
**Зависит от:** 2
**Где:** `application/auth/`, `application/endpoints/v1/auth.py`, `application/endpoints/v1/admin.py`, `application/endpoints/v1/dependencies.py`, `authbot.py`, сервис `authbot` в compose.
**Что:**
- Отдельный бот входа (не боты пользователей). `AuthService`: старт входа (токен в Redis, 5 мин), подтверждение ботом, опрос, сессии в Redis (30 дней), выход, одобрение/блокировка.
- Ручки по контракту: `/auth/telegram/start`, `/auth/telegram/poll`, `/auth/logout`, `/auth/me`, `/admin/users*`.
- Зависимости `session_user`, `current_user` (403 для pending/blocked), `require_admin`; проверка `Origin`; лимиты частоты (429).
- Процесс бота входа: `/start login_<token>`, уведомление админов с кнопками ✅/❌, уведомление пользователя о решении. Админы — из `AUTH__ADMIN_TELEGRAM_IDS`.
**Готово, когда:** вход через бота работает с фронта; новый пользователь ждёт; админ одобряет кнопкой.
**Осталось:**
- Лимиты частоты считаются по `request.client.host`: за nginx uvicorn нужно запускать с `--proxy-headers`
  и `--forwarded-allow-ips`, иначе все клиенты — один IP (к этапу 12).
- Пользователь, убранный из `AUTH__ADMIN_TELEGRAM_IDS`, остаётся админом в БД — снимать роль вручную или решить иначе.

### Этап 4. Блоки и граф — ✅
**Зависит от:** 1 (можно параллельно с 2–3)
**Где:** `application/blocks/` (`base.py`, `registry.py`, `graph.py`, `templates.py`, `schedule/`, `telegram/`, `conditions/`), `application/services/blocks.py`, `application/endpoints/v1/blocks.py`.
**Что:**
- База блока, `RetryableError`/`FatalError`, протокол `ExecutionContext`, реестр.
- Модель графа, `check_structure` (при сохранении), `validate_graph` (при публикации, ошибки с `loc` по узлам).
- Шаблоны `{{ }}` с сохранением типа.
- Блоки: `schedule.daily`, `telegram.message_received`, `condition.text_contains`, `telegram.send_message`.
- `GET /api/v1/blocks` — каталог с JSON Schema (`x-widget: credential`, `x-template`).
- Основа — `for_claude/executor_example` (проверенный прототип).
**Готово, когда:** фронт строит палитру и формы из настоящего каталога.
**Осталось:** `for_claude/` в `.gitignore` — прототип `executor_example` есть только локально; для этапа 7
решить, переносить ли его (или его выводы) в репозиторий.

### Этап 5. Автоматизации в API — ✅
**Зависит от:** 2, 3, 4
**Где:** `application/models/api/automations.py`, `application/services/automations.py`, `application/endpoints/v1/automations.py`, `application/repositories/rabbitmq/` (`topology.py`, `publishers.py`), `application/models/messages/`.
**Что:**
- CRUD, `PUT /draft` (409 при конфликте ревизии), `publish`, `activate`/`deactivate` (статус в БД + `ControlMessage`), `test-run`, `GET /versions/{v}`.
- Топология RabbitMQ в одном месте; `declare_topology` из API и executor.
**Готово, когда:** фронт создаёт, сохраняет, публикует и включает схемы на настоящем бэке.
**Осталось:**
- Гонка при публикации: сервис проверяет черновик, а `AutomationRepository.publish` под блокировкой читает
  `draft_graph` заново — сохранённый между ними черновик публикуется без полной проверки. Передавать в `publish`
  проверенную `draft_revision` и отвечать 409 при расхождении.
- `test-run` вставляет строку `executions` (`queued`) из API, а по разделу 3 `CLAUDE.md` писатель `executions` —
  только executor. Решение записать в «Принятые решения»; `docs/executor-design.md`, на который ссылается код,
  в репозитории нет.
- Поиск по имени (`ILIKE`) не экранирует `%` и `_`.
- `validate`, `GET /versions`, `restore` — `x-release: later` в контракте; метод `list_versions` в репозитории уже есть.
- `ControlMessage` и `RunMessage` публикуются, но их никто не читает — подписчики в этапах 7–8.

### Этап 6. Подключения (credentials) — ✅
**Зависит от:** 2, 3
**Где:** `infrastructure/crypto.py`, `application/auth/` или `application/services/credentials.py`, реестр типов подключений, `application/endpoints/v1/credentials.py`.
**Что:** шифрование (Fernet, `CREDENTIALS_KEY`); типы `telegram_bot`, `google_service_account`; проверка при создании; секреты никогда не отдаются; 409 при удалении используемого; проверка `credential_id` при публикации.
**Готово, когда:** пользователь подключает своего бота и выбирает его в блоке.
**Осталось:**
- `PATCH /credentials/{id}` — `x-release: later` в контракте.
- Использование подключения (409 при удалении) ищется только по полю `settings.credential_id`: блок с полем
  подключения под другим именем проверка не увидит. Сейчас все блоки используют `credential_id`.

> **Этапы 7–15 — план до MVP, согласован 2026-10-22** (решения Р1–Р18 — в разделе «Решения по MVP»).
> Порядок (Р18): 7 → 7.1 → 8 → (9 ∥ 11 ∥ 12) → 10 → 13 → 14 → 15. Таблицы и ИИ не зависят от триггеров и проверяются
> тестовым запуском; ожидание событий опирается на слушатель Telegram этапа 8.

### Этап 7. Каркас executor — ✅
**Зависит от:** 4, 5, 6
**Где:** `application/executor/` (`engine.py`, `context.py`, `container.py`, `consumers/run.py`), `application/clients/bot.py`,
`application/blocks/telegram/base.py`, `executor.py`, `core/container.py`, `settings.py` + `.env.example` (`EXECUTOR__RUN_TIMEOUT`).
**Что:**
- `Engine.execute(execution_id)`: запуск уже `success`/`failed` → повторная доставка, выйти; граф — снимок черновика или
  опубликованная версия; `mark_running`; уже записанные шаги не повторяются (их `output` и `port` из БД).
- Обход в топологическом порядке, каждый узел не больше одного раза: узел выполняется, если в него входит хотя бы одна
  активная связь, иначе — шаг `skipped`.
- Шаг: шаблоны → `parse_settings` → таймаут блока → `run`; повторы `RetryableError` по `block.retry` в процессе
  (пауза до 20 с, длинные — после MVP, Р15); `FatalError` → шаг и запуск `failed` с текстом для пользователя;
  прочие исключения — «Внутренняя ошибка блока» (граница); общий таймаут `RUN_TIMEOUT`.
- `RunContext.telegram(credential_id)`: подключение только владельца, тип `telegram_bot`, расшифровка, бот из `TelegramBots`.
- `clients/bot.py` — обёртка над ботами пользователей (не бот входа): `TelegramBots` + `TelegramBotClient`, методы получают
  бота и параметры, ошибки aiogram → `RetryableError`/`FatalError`.
- `TelegramActionBlock` — база Telegram-блоков: блок = форма + `call(bot, settings, ctx)`.
- Р1: `Engine` — `Scope.REQUEST` (внесено в `CLAUDE.md` §6.1, 2026-10-22).
**Готово, когда:** «Тестовый запуск» с сайта отправляет сообщение в Telegram, шаги в БД.
**Проверка:** схема «Сообщение → Отправить сообщение»: сообщение пришло, `executions.status = success`, по шагу на узел;
убить executor посреди запуска (пауза в `send_message`) → после рестарта запуск доведён до конца.
**Сделано (2026-10-21, ветка `feature/s7-executor-core`):**
- `clients/bot.py` (`send_message`, `get_updates`), старый `BotService` удалён; `blocks/telegram/base.py`, `send_message`
  и `message_received` на базе (каталог не изменился).
- `executor/context.py`, `executor/engine.py`, `executor/consumers/run.py` (`REJECT_ON_ERROR`), `executor/container.py`,
  `EXECUTOR__RUN_TIMEOUT`, `ExecutionRepository.list_steps`.
- `docker-compose.yaml`: сервис `frontend`, healthcheck `backend`, `rabbitmq` для `authbot`; `COMPOSE_PROFILES=app` — всё
  поднимается `docker compose up -d`.
- Проверено на локальной инфраструктуре: ветка `false` → `skipped`, запуск `success`; ветка `true` → реальный вызов Telegram.
**Осталось:**
- Проверка с сайта настоящим ботом и продолжения после убийства executor.
- Сбой инфраструктуры в подписчике (БД недоступна) → задача отклоняется, запуск остаётся `queued` до сверки этапа 8.

### Этап 7.1. Исправления перед MVP — ✅
**Зависит от:** 7
**Где:** `application/auth/`, `application/clients/login_bot.py`, `infrastructure/connectors/rabbitmq.py`,
`application/repositories/rabbitmq/publishers.py`, `application/services/automations.py`, `application/services/credentials.py`,
`application/repositories/postgresql/` (`automations.py`, `credentials.py`), `core/models/base/logger_api_route.py`, `core/logger.py`,
`application/blocks/` (`graph.py`, `base.py`), `application/clients/credential_checks.py`, `docker-compose.yaml`, миграция `0007`.
**Что:**
- Вход: в боте подтверждение кнопкой «Это я, войти» вместо мгновенного подтверждения по `/start` (перехват входа ссылкой).
- `--forwarded-allow-ips` — только адрес nginx; в проде порт 5003 не публикуется.
- Брокер API и бота входа подключается при первой публикации: без RabbitMQ вход и список автоматизаций работают.
- `publish` с проверенной `draft_revision` (409 при расхождении); `activate` проверяет подключения версии;
  экранирование `%`/`_` в поиске; `soft_delete` атомарно с проверкой статуса и обнуляет `active_version`.
- Логи: логгер по имени модуля, а не по URL (утечка памяти); Р3 — в лог запроса только метод, путь, статус,
  длительность, `request_id`; поле `origin` для логгеров `allautimize.*`.
- Граф: лимиты (узлы ≤ 200, тело запроса), кэш `settings_schema`/`output_schema` на класс блока, формат id узла `[A-Za-z0-9_-]`.
- Лёгкий healthcheck для docker (процесс жив), полная проверка зависимостей — отдельно и реже.
- Проверка токена Telegram: все ошибки Telegram → 422/503, не 500 (через `TelegramBotClient`).
- Р2: токен бота уникален во всём сервисе — хэш токена в `credentials` с уникальным индексом (миграция `0007`),
  второе подключение того же бота → 409 с понятным текстом.
- Убрать из кода ссылку на несуществующий `docs/executor-design.md` (решение о строке `queued` тестового запуска —
  в `CLAUDE.md` §3 и §13).
- `uv remove psycopg2-binary`; удалить мёртвый код (`collect_response`, `to_psql`, `token_based_verification`, `models/app/event.py`).
**Готово, когда:** вход требует подтверждения в боте; остановленный RabbitMQ не ломает вход и список автоматизаций;
второе подключение того же бота отклоняется; в логах нет тел запросов; память API не растёт от новых id в путях.
**Сделано (2026-10-22, ветка `development`, проверено на VPS; вход кнопкой проверен вручную):**
- Вход: `/start login_<token>` → вопрос и кнопка «Это я, войти» (`login:<token>`); подсказка на странице входа.
- uvicorn доверяет X-Forwarded-* только nginx (своя подсеть compose `APP_SUBNET`, адрес `NGINX_IP`); порт API — только
  127.0.0.1; healthcheck docker — `/api/v1/system/live`, полная проверка — `/health`.
- Брокер API и бота входа подключается в `RabbitTopology.ensure` (таймаут 5 с): без RabbitMQ вход отвечает 200.
- `publish` с `expected_revision` (409), `activate` проверяет подключения версии (422), поиск с `ESCAPE`,
  `soft_delete` одной UPDATE со статусом и `active_version = NULL`.
- Логи: логгер модуля, одна строка на запрос (метод, путь, статус, длительность, `request_id`), `origin=app` для `allautimize.*`.
- Граф: ≤ 200 узлов, ≤ 1000 связей, id узла `[A-Za-z0-9_-]`; тело > `API__MAX_BODY_SIZE` (1 МБ) → 413; кэш JSON Schema блоков.
- Проверка токена бота через `TelegramBotClient.get_me`: ошибки Telegram → 422/503.
- Р2: миграция `0007` (`secret_hash` + уникальный индекс), 409 на второй бот; хэши старых заполняет API при старте
  (на VPS: 1 бот, дублей нет).
- Ссылки на `docs/executor-design.md` убраны; удалены `collect_response`, `to_psql`, `token_based_verification`, `models/app/event.py`.
**Осталось:**
- `psycopg2-binary` не удалён: это драйвер Postgres для yoyo (сервис `migrate`). Удалить можно только вместе с переходом
  yoyo на другой драйвер (например `psycopg` 3) — решение разработчика.

### Этап 8. Триггеры и одновременная работа автоматизаций — ✅
**Зависит от:** 7.1
**Где:** `application/executor/` (`trigger_manager.py`, `run_starter.py`, `consumers/control.py`,
`workers/` — `base.py`, `scheduler.py`, `telegram_listener.py`, `reconciler.py`), `application/repositories/redis/`
(`locks.py`, `dedup.py`), `repositories/rabbitmq/topology.py` (очередь `control.<instance_id>`),
`application/blocks/schedule/`, `application/blocks/telegram/message_received.py`, миграция `0008` (`trigger_error`),
`models/api/automations.py`, контракт `openapi.yaml`.
**Что:**
- `RedisLock` (`SET NX PX` + продление и снятие Lua по токену), `Dedup.first_time` (`SET NX EX`).
- `RunStarter.start(automation_id, version, payload, dedup_key)`: дедупликация → строка `queued` → `RunMessage`.
- `TriggerManager` (`Scope.APP`): индекс включённых автоматизаций и их триггеров; `activate`/`deactivate`/`reconcile`.
- Control: очередь `control.<instance_id>` (exclusive, auto-delete) на fanout `autoflow.control`.
- `BaseWorker`: цикл с интервалом, граница `except Exception` на итерацию; по Р1 воркер открывает `async with container()`
  на итерацию.
- `ScheduleWorker`: тик раз в 20 с у лидера (`executor:scheduler:leader`); моменты между прошлым тиком (Redis) и сейчас;
  догоняющий запуск не дальше `EXECUTOR__SCHEDULE_CATCHUP` (1 ч); ключ `schedule:<automation_id>:<момент>`.
- `TelegramListener`: один long polling на подключение, даже если бот в нескольких автоматизациях; блокировка
  `tg:poll:<credential_id>`; `offset` в Redis; дедупликация `tg:<credential_id>:<update_id>`; событие проходит `matches`
  всех подписанных автоматизаций. `allowed_updates`: `message`, `message_reaction` (реакции — для этапа 10).
- Р4: `schedule.daily` v2 — список времён (`times: ["09:00","13:00","18:00"]`), часовой пояс, дни недели; v1 остаётся в реестре.
- `telegram.message_received` v2: фильтры — чаты; тип содержимого (текст / фото / любое); условие на текст или подпись
  (Р5: «содержит» / «равно» / «начинается с», регистр по выбору). Выход: `text` (текст или подпись), `has_photo`,
  `photo` (`file_id` самого большого размера, `file_unique_id`, размеры); v1 остаётся в реестре.
- Р6: `trigger_error` у автоматизации (запись — executor, через отдельную колонку; показ — API и фронт, изменение контракта):
  «бота опрашивает другая программа или включён webhook», «токен отозван»; очищается после успешного опроса.
- Подсказка в форме подключения: privacy mode бота (@BotFather → /setprivacy → Disable), админ группы — для реакций.
**Готово, когда:** у двух пользователей одновременно работают по 3–5 автоматизаций; расписание срабатывает 3 раза в день;
сообщение с нужным текстом или фото запускает схему; всё переживает перезапуск executor.
**Проверка:** расписание на ближайшие минуты → запуски без дублей; executor остановлен на 10 мин → один догоняющий запуск;
два экземпляра executor → без дублей, бот опрашивается один раз; бот занят другой программой → `trigger_error` на сайте.

### Этап 9. История запусков — ✅
**Зависит от:** 7 (параллельно с 11 и 12 после 8)
**Где:** `application/services/executions.py`, `application/endpoints/v1/executions.py`, `application/models/api/executions.py`,
`application/repositories/postgresql/executions.py`.
**Что:**
- `list_page`: фильтры `from`/`to` из контракта.
- `ExecutionService`: видимость по владельцу (чужое → 404, админ — всё).
- `listExecutions`, `getExecution`; модели — имена схем контракта; шаги по `started_at`, включая `skipped` и `waiting` (этап 10).
**Готово, когда:** фронт показывает историю, результат тестового запуска и подсветку узлов на настоящих данных.

### Этап 10. Ожидание событий: «Ждать сообщение» и «Ждать реакцию» — ✅
**Зависит от:** 8, 9
**Где:** миграция `0009` (`execution_waits`), `application/repositories/postgresql/waits.py`, `application/blocks/base.py`
(результат «ждать»), `application/executor/` (`engine.py`, `workers/telegram_listener.py`, `workers/wait_timeouts.py`),
`application/blocks/telegram/` (`wait_message.py`, `wait_reaction.py`), контракт (`waiting`).
**Что:**
- Р7: «прочитать сообщение» и «получить реакцию» — через ожидание события: у Bot API нет методов «сообщение по id»
  и «реакции на сообщение», события приходят только входящими обновлениями.
- Механизм: блок возвращает «ждать» (подписка: бот, чат, фильтр, срок) → шаг и запуск `waiting`, строка в
  `execution_waits` (писатель — executor) → подходящее событие из `TelegramListener` или срок из `WaitTimeoutWorker`
  продолжает запуск (`RunMessage` с данными события) с этого узла.
- Р8: срок ожидания до 7 суток; время ожидания не входит в `RUN_TIMEOUT`.
- «Ждать сообщение»: бот, чат, фильтры (текст / фото, от кого, ответ на сообщение — например `{{ n2.message_id }}`), срок.
  Выходы «Получено» / «Время вышло»; выход — сообщение как у триггера, включая фото.
- «Ждать реакцию»: бот, чат, `message_id` (обычно из «Отправить сообщение»), какие эмодзи считать (пусто — любые), срок.
  Выходы «Реакция» / «Время вышло»; выход — эмодзи и пользователь. Бот должен быть администратором группы.
- Р9: статус `waiting` у запуска и шага — в контракт вместе с `trigger_error` (одно изменение, согласовать с фронтом).
**Готово, когда:** «отправить → дождаться реакции» ведёт по 👍 и 👎 в разные ветки, без реакции — «Время вышло»;
«отправить вопрос → дождаться ответа» продолжает схему с текстом ответа; ожидание переживает перезапуск executor.

### Этап 11. Google Таблицы — ✅
**Зависит от:** 7 (параллельно с 9 и 12)
**Где:** `application/clients/google_sheets.py` (+ общий код токена из `credential_checks.py`), `application/blocks/base.py`
(`ExecutionContext.google_sheets`), `application/executor/context.py`, `application/blocks/google_sheets/`
(`read_range.py`, `append_row.py`), `application/services/credential_types.py` (подсказка про доступ).
**Что:**
- Клиент: Sheets API v4 через `httpx` (без новых зависимостей), токен по JWT сервисного аккаунта с кэшем на подключение,
  таймауты; 429/5xx → `RetryableError`, 4xx → `FatalError` («нет доступа: откройте таблицу для <client_email>»).
- Подключение «Сервисный аккаунт Google» (уже есть): пользователь вставляет JSON-ключ; подсказка «откройте доступ к таблице
  для `client_email`».
- «Прочитать диапазон»: таблица (ссылка или ID), диапазон `Лист1!A1:C10` (шаблоны разрешены), «первая строка — заголовки».
  Выход: `values` (строки списками, `{{ n2.values.0.1 }}`), `rows` (объекты по заголовкам), `text`, `row_count`.
- Р11: `text` — строка на строку таблицы, ячейки через « | ».
- Р10: «Добавить строку»: таблица, лист, значения ячеек (шаблоны). Выход: диапазон добавленной строки.
**Готово, когда:** по тестовому запуску содержимое диапазона приходит сообщением; сообщение из Telegram дописывается строкой.

### Этап 12. OpenRouter и файлы Telegram — ✅
**Зависит от:** 7 (параллельно с 9 и 11)
**Где:** `core/settings.py` + `backend/.env.example` (`OPENROUTER__*`, `AI__DAILY_LIMIT`), `application/clients/openrouter.py`,
`application/clients/bot.py` (`download_file`, `send_photo`), `application/blocks/base.py` (`ExecutionContext.ai`),
`application/executor/context.py`, `application/blocks/ai/ask.py`, `application/blocks/telegram/send_photo.py`,
`application/repositories/redis/` (счётчик лимита).
**Что:**
- Настройки: `OPENROUTER__BASE_URL`, `OPENROUTER__DEFAULT_MODEL`, `OPENROUTER__TIMEOUT`, `OPENROUTER__MAX_TOKENS`,
  `OPENROUTER__KEY_CACHE_TTL`, `OPENROUTER__MODELS_CACHE_TTL`.
- **Решение владельца (2026-10-22): аккаунты ничего не делят** — ключа OpenRouter проекта нет, у каждого пользователя
  своё подключение «OpenRouter» (API-ключ, шифруется как остальные, проверка `GET /key`). Google — тоже только своё
  подключение. Блок «Запрос к ИИ» требует подключение, как Telegram/Google; поле с подключением другого типа —
  `x-credential-type` (бот для фото). Ключ в логи не попадает.
- Клиент OpenRouter (`Scope.APP`, `httpx`), `ExecutionContext.ai(credential_id)`.
- `bot.py`: `download_file(bot, file_id)` с лимитом 20 МБ (Bot API); фото уходит в OpenRouter как base64 —
  ссылки Telegram с токеном бота наружу не передаются.
- «Запрос к ИИ»: модель (любая модель OpenRouter, Р12), системная инструкция, запрос (шаблон), необязательное фото
  (бот + `file_id`, например `{{ n1.message.photo.file_id }}`). Выход: `text`, модель, число токенов, стоимость.
- Расходы (контракт v0.9, решение владельца 2026-10-22): карточка подключения OpenRouter показывает расходы ключа
  (`GET /key`, `GET /credits`, кэш в Redis) и «потрачено автоматизациями» за месяц — таблица `ai_usage`
  (писатель — executor, стоимость из usage accounting ответа). Список моделей с ценами — `GET /ai/models` (кэш ~1 ч).
- Р13: лимит ИИ-запросов на пользователя в сутки (`AI__DAILY_LIMIT`, счётчик в Redis), превышение — понятная ошибка шага.
  С собственными ключами это защита от автоматизации, которая по ошибке тратит баланс пользователя.
- Р14: «Отправить фото»: бот, чат, `file_id` или фото из предыдущего узла, подпись (шаблон).
**Готово, когда:** «фото в чате → ИИ описывает → ответ сообщением» работает тестовым запуском и (после этапа 8) по триггеру.

### Этап 13. Надёжность при многих пользователях — ✅
**Зависит от:** 8, 10
**Где:** `application/repositories/redis/rate_limiter.py`, `application/clients/bot.py`, `application/executor/` (`engine.py`,
`run_starter.py`, `workers/reconciler.py`, `workers/cleanup.py`), метрики executor.
**Что:**
- Лимиты Telegram: token bucket в Redis — ~30 сообщ./с на бота, 1/с на чат; превышение → `RetryableError`.
- Лимиты пользователя: не больше N одновременных `running` и M запусков в минуту (настройки); сверх лимита — `failed`
  «Превышен лимит запусков».
- Сверка: зависшие `running` старше `2 × RUN_TIMEOUT` → `failed` «Запуск прерван»; потерянные `queued` → повторная публикация.
- Очистка истории старше 30 дней пачками (лидер, раз в сутки); просроченные `execution_waits`.
- Метрики executor (`prometheus_client`): запуски по статусам, длительность шагов, активные триггеры, опрашиваемые боты.
- Р15: отложенные повторы через RabbitMQ (TTL + DLX) и DLQ — после MVP.
**Готово, когда:** 429 от Telegram, падение executor посреди запуска и нагрузка одного пользователя не ломают работу других.

### Этап 14. Приёмка MVP — ✅
**Зависит от:** 7.1, 8, 9, 10, 11, 12, 13
**Где:** чистый стенд (`docker compose up -d`), сайт, два аккаунта Telegram.
**Что (Р16):** ручной прогон сценариев:
1. Расписание 09:00 / 13:00 / 18:00 → сообщение в группу.
2. Сообщение с текстом «отчёт» → ответ.
3. Фото в чате → ИИ описывает → ответ сообщением.
4. По расписанию: таблица → её содержимое в сообщении.
5. Отправить сообщение → дождаться реакции → 👍 и 👎 ведут в разные ветки, без реакции — «Время вышло».
6. Отправить вопрос → дождаться ответа → ответ в ИИ → результат в чат.
7. Два пользователя, по 5 автоматизаций; один бот в нескольких автоматизациях одного пользователя; чужое подключение
   использовать нельзя.
**Готово, когда:** все сценарии проходят; найденные ошибки исправлены или записаны с решением «после MVP».
**Статус (2026-10-22):** автоматическая приёмка на чистом стенде с моками Telegram/Google/OpenRouter
(`scripts/acceptance/run.sh`) — все сценарии проходят, 2 ошибки executor исправлены; отчёт и список ручных
проверок с настоящими аккаунтами — `docs/mvp-acceptance.md`. Ручные проверки владелец подтвердил 2026-10-22.

### Этап 15. Продакшен — 🔄
**Зависит от:** 14 (+ сборка фронта)
**Где:** сервер, `docker-compose.prod.yaml`, `frontend/nginx/`, процедуры в README.
**Что (Р17 — входит в MVP):**
- nginx из `frontend/nginx` (статика + `/api` → backend), HTTPS через Let's Encrypt; uvicorn с `--proxy-headers`
  и `--forwarded-allow-ips` = адрес nginx; `AUTH__COOKIE_SECURE=true`, `AUTH__ALLOWED_ORIGINS` = домен, `API__DEBUG_MODE=false`;
  наружу открыты только 80/443.
- Бэкапы: ежедневный `pg_dump` вне сервера; `CREDENTIALS_KEY` и `OPENROUTER__API_KEY` — отдельно от бэкапов; один раз проверить
  восстановление на чистой машине.
- Обновление одной командой: `git pull && docker compose build && docker compose up -d` (`migrate` — до старта сервисов).
- Алерты: внешняя проверка health, доля упавших запусков, `trigger_error` → админам через бота входа.
- Ротация логов: драйвер `json-file` с `max-size` и `max-file`.
**Готово, когда:** сервис по домену с HTTPS, бэкап восстанавливается, обновление — одна команда.
**Статус (2026-10-22), процедуры — `docs/operations.md`:** сделано всё, кроме домена: обновление через Docker Compose,
ежедневный зашифрованный бэкап с копией администраторам в Telegram и еженедельной проверкой восстановления
(проверено вручную), оповещения через бота входа (cron), ротация логов, наружу открыты только 22/80/443.

### После MVP
Отложенные повторы через RabbitMQ и DLQ (Р15) · блок «Каждые N минут» · регулярные выражения в фильтрах · блок «Для каждого» ·
вебхуки (Telegram webhook, пользовательские) · экран версий и `validate` · уведомления о сбоях · live-обновление истории ·
совместный доступ · динамические списки в формах · перенос процессов `ggl-sheets-controler`.

---

## Решения по MVP (согласованы 2026-10-22)

| № | Решение |
|---|---|
| Р1 | `Engine` — `Scope.REQUEST`; воркеры — точки входа, `async with container()` на итерацию (`CLAUDE.md` §6.1) |
| Р2 | Токен бота уникален во всём сервисе (хэш токена, уникальный индекс) |
| Р3 | В логах запросов — только метод, путь, статус, длительность, `request_id`; тела не логируются |
| Р4 | `schedule.daily` v2 со списком времён; v1 остаётся в реестре |
| Р5 | Условие на текст в триггере: «содержит» / «равно» / «начинается с», без регулярных выражений |
| Р6 | `trigger_error` у автоматизации, показ на сайте (изменение контракта) |
| Р7 | «Прочитать сообщение» и «получить реакцию» — через ожидание событий (приостанавливаемые запуски) |
| Р8 | Срок ожидания до 7 суток; ожидание не входит в `RUN_TIMEOUT` |
| Р9 | Статус `waiting` у запуска и шага — в контракт вместе с Р6 |
| Р10 | В MVP есть «Добавить строку» в Google Таблицу |
| Р11 | `text` диапазона: строка на строку, ячейки через « \| » |
| Р12 | Ключ OpenRouter — у каждого пользователя свой (решение владельца 2026-10-22: аккаунты ничего не делят); модель — любая модель OpenRouter (проверяется формат id), белого списка нет |
| Р13 | Суточный лимит ИИ-запросов на пользователя |
| Р14 | В MVP есть блок «Отправить фото» |
| Р15 | Отложенные повторы через RabbitMQ и DLQ — после MVP |
| Р16 | Сценарии приёмки — этап 14 |
| Р17 | Продакшен входит в MVP |
| Р18 | Порядок: 7 → 7.1 → 8 → (9 ∥ 11 ∥ 12) → 10 → 13 → 14 → 15 |

**Изменение контракта (одно, согласовать со вторым разработчиком до этапов 8 и 10):** `trigger_error` у `Automation` (Р6),
статус `waiting` у запуска и шага (Р9), отображение новых выходов блоков.

---

## Открытые вопросы

Мягкое удаление и срок хранения истории решены — см. этап 2; приостанавливаемые запуски входят в MVP (Р7, этап 10).

- Домен и сервер для этапа 15; Telegram webhook вместо polling — после MVP.
- Модель по умолчанию и значение суточного лимита (`OPENROUTER__DEFAULT_MODEL`, `AI__DAILY_LIMIT`).
- Лимиты пользователя этапа 13 (одновременные запуски, запуски в минуту).
- Когда и какие тесты начинаем писать.
