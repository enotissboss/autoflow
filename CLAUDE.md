# CLAUDE.md — манифест разработки AutoFlow

> Этот документ обязателен для **всех**, кто пишет код в проекте: для разработчиков и для ИИ-ассистентов.
> ИИ читает его целиком перед любой задачей. Если задача противоречит манифесту —
> ИИ **не делает молча**, а называет противоречие и спрашивает.
> Меняют манифест только люди, через PR, с ревью второго разработчика.

---

## 1. О проекте

AutoFlow — сервис, в котором пользователи (не программисты) собирают автоматизации бизнес-процессов
из блоков в виде блок-схемы на сайте. Схема сохраняется как JSON (граф), а отдельный процесс — executor —
выполняет её: ловит события (расписание, сообщения в Telegram), вызывает внешние API (Telegram, Google Sheets…)
и записывает результат каждого шага.

**Главный принцип: бизнес-логика живёт в конфигурации (схемах пользователей), а не в коде.**
Код даёт универсальные строительные блоки. Никогда не пишем код под конкретный процесс конкретного клиента
(«если чат такой-то — сделать то-то»). Если задача звучит так — это новый универсальный блок или новая настройка блока.

---

## 2. Стек

| Область | Технология | Версия (из `uv.lock`) |
|---|---|---|
| Язык | Python | 3.12 (`backend/.python-version`) |
| Менеджер зависимостей | uv | — |
| HTTP API | FastAPI + uvicorn | 0.136 / 0.44 |
| Очереди | RabbitMQ через FastStream | FastStream 0.6 |
| DI | dishka | 1.9 |
| Модели и настройки | pydantic 2, pydantic-settings | 2.12 / 2.13 |
| БД | PostgreSQL 16, драйвер asyncpg | asyncpg 0.31 |
| Миграции | yoyo-migrations (`backend/migrations`) | — |
| Кэш, блокировки, сессии | Redis 7, `redis.asyncio` | redis-py 7 |
| Telegram | aiogram 3 | 3.27 |
| HTTP-клиенты | httpx | 0.28 |
| Метрики | prometheus-fastapi-instrumentator | 7.1 |
| Окружение | Docker, docker compose | — |
| Frontend | React + TypeScript + Vite, TanStack Query, openapi-typescript/openapi-fetch, React Flow, @rjsf | см. `frontend/frontend_contract/README.md` |

**Новые зависимости** добавляются только после согласования с владельцем зоны (раздел 10) и через `uv add`.
ИИ не добавляет зависимости сам — предлагает и объясняет зачем.

---

## 3. Процессы

Одна кодовая база backend — три процесса. Каждый собирает свой DI-контейнер из общих провайдеров
и своих (`core/container.py`).

| Процесс | Точка входа | Что делает | Что ему запрещено |
|---|---|---|---|
| **API** | `allautimize/main.py` (+ `lifespan.py`) | HTTP для фронта: пользователи, схемы, версии, подключения, история | Выполнять схемы, слушать Telegram, держать фоновые циклы |
| **Executor** | `allautimize/executor.py` | Принимает команды из RabbitMQ, слушает триггеры, выполняет схемы, пишет результаты | Отдавать HTTP фронту, менять схемы и настройки пользователей |
| **Бот входа** (этап 3) | `allautimize/authbot.py` | Вход на сайт через Telegram, подтверждение доступа админом | Всё, что не про авторизацию |

**Связь между процессами:**
- API → executor: только через RabbitMQ (команды `automation.activated` / `deactivated` / `test_run`).
- Executor → API: никак напрямую. Результаты пишутся в Postgres, API их читает.
- Frontend → backend: только HTTP `/api/v1/*` по контракту (раздел 7). Никогда напрямую в БД, RabbitMQ, executor.
- Общее состояние между экземплярами executor — Redis (блокировки, лимиты, дедупликация).

**Кто чем владеет в БД:** у каждой таблицы один процесс-писатель.
API пишет `users`, `automations`, `automation_versions`, `credentials`; executor пишет `executions`, `execution_steps`.
Единственное исключение: API создаёт строку `executions` в статусе `queued` для тестового запуска — сайт сразу получает
id запуска и опрашивает его; всё после `queued` пишет только executor.

---

## 4. Структура проекта

```
AllAutomize/
├── AGENTS.md                      ← этот документ
├── CLAUDE.md                      ← подключает AGENTS.md для Claude Code
├── docs/
│   └── development-plan.md        ← план разработки по этапам (раздел 12)
├── docker-compose.yaml            ← инфраструктура + backend, executor, бот входа, сайт (профиль app)
├── .env.example                   ← переменные инфраструктуры для compose
├── backend/
│   ├── pyproject.toml, uv.lock, .python-version
│   ├── .env.example               ← переменные приложения
│   ├── app.Dockerfile, .dockerignore, logging.yaml, yoyo.ini
│   ├── migrations/                ← SQL-миграции yoyo
│   └── allautimize/
│       ├── main.py                ← точка входа API
│       ├── lifespan.py            ← жизненный цикл API (только ресурсы API)
│       ├── executor.py            ← точка входа executor
│       ├── authbot.py             ← точка входа бота входа (этап 3)
│       ├── core/                  ← основа: settings, logger, базовые модели и исключения, сборка DI
│       │   ├── settings.py
│       │   ├── logger.py
│       │   ├── container.py       ← create_api_container / create_executor_container / create_authbot_container
│       │   └── models/            ← BaseModel, BaseAPIException, исключения, типы
│       ├── infrastructure/        ← подключения и middleware, без бизнес-логики
│       │   ├── connectors/        ← провайдеры Postgres, Redis, RabbitMQ (create_broker)
│       │   └── middlewares/       ← обработчики ошибок, токен-авторизация сервисов
│       └── application/           ← всё, что относится к самому проекту
│           ├── models/            ← api/ (контракт с фронтом), db/ (строки таблиц), messages/ (RabbitMQ), app/
│           ├── repositories/      ← доступ к данным: postgresql/, redis/, rabbitmq/ (публикаторы, топология)
│           ├── clients/           ← внешние API: base_client.py, bot.py (Telegram), google_sheets.py…
│           ├── services/          ← бизнес-логика API
│           ├── auth/              ← авторизация: сервис, обработчики бота входа (этап 3)
│           ├── blocks/            ← блоки схем, граф, реестр, шаблоны {{ }}
│           ├── endpoints/         ← HTTP-ручки (только API)
│           └── executor/          ← код только executor
│               ├── consumers/     ← подписчики RabbitMQ (RabbitRouter)
│               ├── workers/       ← фоновые циклы: планировщик, Telegram-слушатель, сверка
│               └── (engine.py, context.py, trigger_manager.py, container.py — этапы 7–8)
└── frontend/                      ← фронтенд (зона второго разработчика)
    └── frontend_contract/         ← openapi.yaml + README: контракт API
```

**Правило размещения:** код, нужный только одному процессу, лежит в папке этого процесса
(`endpoints/` — API, `executor/` — executor, `auth/` — бот входа). Всё остальное в `application/` — общее.

---

## 5. Слои и правила зависимостей

```
endpoints / executor.consumers / executor.workers / auth (обработчики бота)   ← точки входа в логику
        │
        ▼
services / executor (engine, trigger_manager)                                   ← бизнес-логика
        │
        ├──▶ repositories   (Postgres, Redis, RabbitMQ)
        ├──▶ clients        (внешние API)
        └──▶ blocks         (реестр блоков, граф, валидация)

core, infrastructure ← используются всеми, сами не знают про application
```

| Модуль | Может импортировать | Не может импортировать |
|---|---|---|
| `core` | только сторонние библиотеки | `application`, `infrastructure` (кроме `core/container.py`, который собирает всё) |
| `infrastructure` | `core` | `application` |
| `application/models` | `core` | всё остальное в `application` |
| `application/repositories` | `core`, `infrastructure`, `application/models` | `services`, `endpoints`, `executor`, `blocks` |
| `application/clients` | `core`, `application/models`, `application/blocks/base` (только ошибки `RetryableError`/`FatalError`) | `services`, `repositories`, `endpoints`, `executor` |
| `application/blocks` | `core`, `application/models`, **только протокол** `ExecutionContext` | `services`, `repositories`, `clients`, `endpoints`, `executor`, `dishka` |
| `application/services` | `core`, `models`, `repositories`, `clients`, `blocks` | `endpoints`, `executor`, `fastapi` (кроме типов), `faststream` |
| `application/executor` | всё из `application`, кроме `endpoints` | `endpoints`, `fastapi` |
| `application/endpoints` | `core`, `models`, `services` | `repositories` и `clients` напрямую, `executor`, `blocks` (кроме чтения каталога через сервис) |

**Ключевое:** ручка не ходит в БД сама, блок не знает про dishka и репозитории, сервис не знает про HTTP и очереди.

---

## 6. Стиль программирования

### 6.1. ООП и DI — обязательно

- **Всё, что имеет зависимости или состояние, — класс:** сервисы, репозитории, клиенты, публикаторы, воркеры, блоки, движок.
  Свободные функции — только для чистых вспомогательных преобразований без зависимостей.
- **Зависимости передаются через конструктор.** Класс не создаёт свои зависимости сам и не берёт их из глобальных переменных.
  ```python
  class AutomationService:
      def __init__(self, automations: AutomationRepository, control: ControlPublisher) -> None:
          self._automations = automations
          self._control = control
  ```
- **Каждая сущность регистрируется в DI** — в `container.py` своего пакета:
  `application/services/container.py`, `application/repositories/postgresql/container.py`,
  `application/clients/container.py`, `application/executor/container.py` и т. д.
  ```python
  class ServiceProvider(Provider):
      automation_service = provide(AutomationService, scope=Scope.REQUEST)
  ```
  Провайдер подключается к нужному процессу в `core/container.py`.
- **Scope:**
  - `Scope.APP` — один объект на процесс: подключения, пулы, брокер, HTTP-клиенты, реестры (боты, блоки),
    воркеры, `TriggerManager`.
  - `Scope.REQUEST` — на запрос/сообщение: репозитории (берут соединение из пула), сервисы, работающие с ними,
    движок executor (`Engine`): у него нет состояния, а репозитории ему нужны на каждую задачу.
- **Получение из контейнера** (`FromDishka[...]`, `container.get(...)`) — **только** в точках входа:
  ручки, подписчики FastStream, обработчики бота, воркеры executor, `main.py`, `executor.py`, `authbot.py`, `lifespan.py`.
  Воркер (`Scope.APP`) получает контейнер в конструкторе и на каждую итерацию открывает
  `async with container() as request:` — из него берёт репозитории и сервисы этой итерации.
  В сервисах, репозиториях, блоках, движке `container.get` запрещён.
- **Запрещено в новом коде:** `SingletonMeta` и другие синглтоны (единственность даёт `Scope.APP`),
  глобальные изменяемые переменные, состояние в атрибутах класса (`_storage = {}` на уровне класса),
  создание брокера/подключений при импорте модуля.

### 6.2. Общие правила кода

- Python 3.12, **полная типизация**: аргументы, возвращаемые значения, атрибуты. `Any` — только с обоснованием.
- **Асинхронно везде.** Блокирующие вызовы (синхронные SDK, например googleapiclient) — только через `asyncio.to_thread`.
  `time.sleep` запрещён.
- **Pydantic-модели** наследуются от `allautimize.core.models.base.BaseModel`.
  Модели API (`models/api/`), строки БД (`models/db/`) и сообщения очередей (`models/messages/`) — разные классы.
- **Настройки** — только через `allautimize.core.settings.settings`. Никаких `os.getenv` в коде.
  Новая переменная → поле в `settings.py` + строка в `backend/.env.example` (формат `{{ALLAUTOMIZE_*}}`).
- **Логи** — `get_logger(__name__)` из `core.logger`, контекст через `extra={"context": {...}}`
  (`request_id`, `automation_id`, `execution_id`, `node_id`). **Секреты не логируются никогда**
  (токены, пароли, ключи, cookie, содержимое подключений).
- **Исключения:**
  - Ошибки для HTTP — наследники `BaseAPIException` (`NotFoundError`, `ConflictError`, `ForbiddenError`, `UnAuthorized`, …)
    из `core/models/exceptions`. Ответ — в едином формате `{code, message, request_id, details?}`.
  - Ошибки блоков и клиентов внешних API — `RetryableError` (сеть, 5xx, 429) и `FatalError` (4xx, неверные данные).
  - Широкий `except Exception` — только на границе (обработчик ошибок API, итерация воркера) и с логированием.
    Проглатывать ошибки и возвращать пустой результат запрещено.
- **Внешние вызовы** — всегда с явным таймаутом.
- **Форматирование:** black (100), isort (profile black), flake8, mypy — через pre-commit (`pre-commit install`).
- **Docstrings** — Google style (`Args:`, `Returns:`, `Raises:`), как в существующем коде.
- **Имена:** классы `PascalCase`, функции и переменные `snake_case`, константы `UPPER_SNAKE_CASE`,
  приватное — с `_`. Файлы — по сущности: `automations.py`, а не `utils2.py`.

### 6.3. Как добавить сущность (чек-лист)

1. Класс в нужном слое (раздел 5), зависимости — в конструкторе.
2. Регистрация в `container.py` своего пакета с правильным `scope`.
3. Провайдер подключён к нужным процессам в `core/container.py`.
4. Используется из точки входа через `FromDishka[...]`.
5. Новые настройки — в `settings.py` и `.env.example`.

---

## 7. Контракт API с фронтендом

- Источник правды о ручках — **`frontend/frontend_contract/openapi.yaml`** (сейчас v0.9).
  Позже backend отдаёт тот же контракт по `/api/openapi.json`.
- **Сначала контракт, потом код.** Изменение ручки или модели: правка `openapi.yaml` (+ версия и раздел «Изменения» в README контракта)
  → согласование со вторым разработчиком → код на обеих сторонах.
- Имена Pydantic-моделей ответов/запросов = имена схем в контракте (`Automation`, `Draft`, `ExecutionDetail`…).
- Все ручки — под `/api/v1`, у каждой `response_model` и `operation_id` = `operationId` из контракта.
- Ошибки — единый формат `Error`; ошибки валидации — `details: [{loc, msg, type}]`.
- Доступ: пользователь видит только своё (чужое → 404), админ — всё; статусы `pending`/`blocked` → 403.

---

## 8. Модель автоматизаций (кратко)

- **Схема = граф:** `{schema_version, nodes: [{id, type, version, settings, ui}], edges: [{id, source, source_port, target}]}`.
- **Блок** — класс в `application/blocks/` с `type`, `version`, `category` (trigger/condition/action/transform),
  `ports`, `Settings` (Pydantic → JSON Schema формы на фронте), `Output`, `run(settings, ctx)`.
  Регистрируется в `blocks/registry.py`.
- **Блок получает клиентов только через `ExecutionContext`** (`await ctx.telegram(credential_id)`), а не импортом.
  Контекст проверяет, что подключение принадлежит владельцу автоматизации.
- **Данные между узлами** — шаблоны `{{ n1.message.text }}`, только пути, без выполнения кода.
- **Черновик → публикация → версия.** Опубликованные версии неизменяемы, executor выполняет конкретную версию.
- **Версионирование блоков:** новое необязательное поле — та же версия; переименование/удаление/смена типа — новая версия,
  старая остаётся в реестре.
- **Секреты** — только в таблице `credentials` в зашифрованном виде; в схеме — только `credential_id`.

---

## 9. Работа с ИИ-ассистентом

1. **Одна задача — один этап плана (`docs/development-plan.md`) или его часть.** Работа идёт в ветке `development`
   (раздел 10). ИИ не делает работу следующих этапов «заодно»: для будущего кода оставляет `# TODO: этап N — …`.
2. **Перед изменениями** ИИ изучает существующий код затронутых модулей и следует их паттернам.
   Не переписывает несвязанный код, не делает «попутный рефакторинг».
3. **Сначала план, потом код.** Для нетривиальной задачи ИИ показывает: какие файлы создаст/изменит, какие сущности добавит
   и где их зарегистрирует в DI. Код пишет после согласия разработчика.
4. **Границы зон** (раздел 10): ИИ бэкенд-разработчика не трогает `frontend`, и наоборот.
   Общие файлы — только по явной просьбе.
5. **Запрещено без явной просьбы:** менять `.env`, зависимости (`pyproject.toml`, `uv.lock`, `package.json`),
   миграции уже применённые в общей БД, `docker-compose.yaml`, этот манифест, контракт `openapi.yaml`.
6. **Не выдумывать:** архитектуру, контракты, схемы блоков, поведение внешних API — проверять по коду и документации.
   Если информации нет — спросить.
7. **Итог задачи:** что изменено (файлы), что не сделано, какие риски/допущения, как проверить вручную.
8. **Тесты пока не пишем** (отдельное решение позже). Каждая задача проверяется вручную по критериям «Готово, когда» этапа.

---

## 10. Зоны ответственности и git

| Зона | Владелец | Что |
|---|---|---|
| `backend` | Backend-разработчик | Весь Python-код, миграции, Dockerfile backend |
| `frontend` (кроме `frontend_contract/`) | Frontend-разработчик | Весь код фронта, его Dockerfile и nginx |
| Общее | Оба, через PR с ревью второго | `CLAUDE.md`, `docs/development-plan.md`, `frontend/frontend_contract`, `docker-compose.yaml`, корневые `.env.example`, `.gitignore`, `.gitattributes`, `.pre-commit-config.yaml` |

- Ветка по умолчанию — `main`. Прямые пуши в `main` запрещены, только через PR.
- Рабочая ветка — `development`: вся разработка (код, документация, исправления) идёт в ней.
  В `main` изменения попадают через PR из `development`. Отдельные ветки на задачи не создаются.
- Коммиты — Conventional Commits: `feat:`, `fix:`, `refactor:`, `docs:`, `chore:`. Тема — по-русски или по-английски, единообразно в ветке.
- Перед PR: `pre-commit run --all-files`, проект запускается (`docker compose up -d`, API и executor стартуют).
- Окончания строк — LF (`.gitattributes`); секреты в git не попадают (`.gitignore`).

---

### 10.1. Версии и выпуск

- Номер релиза — `MAJOR.MINOR.PATCH`: первое число — крупные изменения, второе — средние,
  третье — мелкие изменения и исправления. Размер изменения определяет, какое число увеличивать.
- Крупный релиз: `0.21.1 → 1.0.0`; средний: `0.21.1 → 0.22.0`;
  мелкий: `0.21.0 → 0.21.1`. При увеличении старшего числа младшие обнуляются.
- Каждая выкладка получает новый номер и запись сверху в `frontend/src/site/changelog.ts`:
  дата, суть изменений и понятное пользователю описание. Крупный номер не привязан к домену или HTTPS.
- Версия продукта, версия API-контракта и версии блоков независимы: их меняют по своим изменениям.
- Выкладка: проверки → commit/push; сборка, миграции и запуск описаны в `docs/DEVELOPER.md` и `docs/operations.md`.

---

## 11. Запуск

```bash
cp .env.example .env                 # заполнить учётные данные инфраструктуры
cp backend/.env.example backend/.env # заполнить переменные приложения (хосты localhost)
docker compose up -d                 # Postgres, Redis, RabbitMQ и миграции
# API, executor и бот входа — из PyCharm (рабочая папка backend):
#   uvicorn allautimize.main:create_app --factory --reload --port 5003
#   python -m allautimize.executor
#   python -m allautimize.authbot
docker compose --profile app up -d --build   # всё в контейнерах: + API, executor, бот входа, сайт
```

`COMPOSE_PROFILES=app` в корневом `.env` включает профиль `app` по умолчанию: всё поднимает обычный `docker compose up -d`
(после изменений в коде — с `--build`). Тогда порт 5003 занят контейнером — API из PyCharm не запустить.

Проверка: `GET http://localhost:5003/api/v1/system/health` → `{"status": "ok"}`; сайт — `http://localhost:8080`;
OpenAPI — `/api/openapi.json`; RabbitMQ UI — `http://localhost:15672`.
Если на машине есть свой PostgreSQL на 5432, задайте другой порт: `POSTGRES_PORT` в корневом `.env`
и `POSTGRES__PORT_EXTERNAL` в `backend/.env`.

---

## 12. План разработки

План по этапам (статусы, «Зависит от», «Где», «Что», «Готово, когда») и открытые вопросы —
в **[`docs/development-plan.md`](docs/development-plan.md)**.

- ИИ читает план **перед любой задачей разработки** (новый код, этап или его часть, исправление в рамках этапа)
  и сверяет задачу с этапом: зависимости выполнены, работа не захватывает следующие этапы (раздел 9).
- Для вопросов по коду, ревью и анализа план читать не обязательно.
- Если задача не относится ни к одному этапу или противоречит плану — ИИ говорит об этом и спрашивает.

---

## 13. Принятые решения

| Решение | Почему |
|---|---|
| Бизнес-процессы — схемы пользователей, код — универсальные блоки | Новый процесс не требует программиста |
| API, executor, бот входа — разные процессы из одной кодовой базы | Деплой сайта не останавливает автоматизации; нет конфликтов polling при нескольких копиях API |
| Брокер: общий `create_broker()`, у API — провайдер с connect/stop, у executor — из контекста FastStream | Один код, разный жизненный цикл |
| Вход через отдельного Telegram-бота, сессии в Redis, подтверждение админом | Без паролей; мгновенная блокировка |
| Контракт сначала (`openapi.yaml`) | Фронт и бэк работают параллельно и не расходятся |
| Опубликованные версии схем неизменяемы | Запуск всегда воспроизводим, правка черновика не ломает работающую автоматизацию |
| Блоки получают клиентов через `ExecutionContext` | Изоляция пользователей, тестируемость, блоки не зависят от DI |
| Блоки — `application/blocks/`; код executor — `application/executor/` | Правило «всё проекта — в application; код одного процесса — в его папке» |
| Строку `queued` тестового запуска создаёт API, остальное в `executions` — executor | Сайт сразу получает id запуска и опрашивает его, даже если executor ещё не взял задачу |
| `Engine` — `Scope.REQUEST`; воркеры — `Scope.APP` и точки входа, `async with container()` на итерацию | Репозитории живут в `Scope.REQUEST`; у движка нет состояния, у воркера — долгий цикл |
| Вся разработка — в ветке `development`, в `main` — через PR из `development` | Решение разработчиков (2026-10-22): одна рабочая ветка вместо веток на каждый этап |
