# AutoFlow — руководство разработчика

AutoFlow — сервис автоматизаций без кода: схемы из блоков (Telegram-бот и аккаунт, Google Таблицы, почта,
HTTP, Bitrix24, amoCRM, Notion, Яндекс.Метрика, ИИ через OpenRouter), совместная правка, группы, «Помощь ИИ».
Текущая версия и история — `frontend/src/site/changelog.ts` (на сайте — `/changelog`).

## Что где

| Часть | Где | Стек |
| --- | --- | --- |
| API | `backend/allautimize/` (`main.py`) | Python 3.12, FastAPI, dishka (DI), asyncpg, pydantic, uv |
| Исполнитель | `backend/allautimize/executor.py`, `application/executor/` | FastStream (RabbitMQ), воркеры: планировщик, Telegram, почта, ожидания |
| Бот входа | `backend/allautimize/authbot.py` | aiogram |
| Браузер | `backend/allautimize/browser.py`, `application/browser/`, `backend/browser.Dockerfile` | Playwright + Chromium (группа зависимостей `browser`), прокси с проверкой адресов |
| Блоки схем | `backend/allautimize/application/blocks/` | реестр — `blocks/registry.py` |
| Миграции | `backend/migrations/` | yoyo, только новые файлы `00NN_*.sql` + `.rollback.sql` |
| Сайт и приложение | `frontend/src/` | Vite, React, TypeScript, Mantine, TanStack Query, @xyflow/react, @rjsf |
| Контракт API | `frontend/frontend_contract/openapi.yaml` | типы фронта: `npm run gen:api` |
| Обложка, Docs, «Что нового» | `frontend/src/site/`, `frontend/docs/*.md` | пререндер `frontend/scripts/prerender.mjs` |

Правила кода и архитектуры — `CLAUDE.md` (слои, именование, ошибки, логи). Коротко о блоке: класс в
`blocks/<группа>/`, `Settings` (форма) + `Output` (данные для следующих блоков) + `run`; внешние сервисы блок
получает только через `ExecutionContext` (`ctx.telegram`, `ctx.http`, `ctx.credential`, `ctx.email`…), клиенты — в
`application/clients/`. Новый блок: регистрация в `blocks/registry.py`, вид в палитре —
`frontend/src/features/flow-editor/blockMeta.ts`, справочник Docs — `uv run python -m allautimize.tools.export_blocks
../frontend/docs/blocks.json` (тест следит за свежестью).

## Локальный запуск

Нужны: Git, Docker, Python 3.12 + [uv](https://docs.astral.sh/uv/), Node.js 20+.

**Только фронт, без бэкенда** (на моках из контракта):

```bash
cd frontend
npm ci
npm run gen:api
npm run mock      # Prism на :4010, отдельный терминал
npm run dev       # http://localhost:5173
```

**Весь сервис в Docker:**

1. `cp .env.example .env` и `cp backend/.env.example backend/.env`, заполнить пароли (любые для локальной базы).
2. Свой тестовый бот входа: @BotFather → `/newbot` → токен в `AUTH_BOT__TOKEN`, имя в `AUTH_BOT__USERNAME`.
   Свой Telegram ID — в `AUTH__ADMIN_TELEGRAM_IDS` (станете администратором).
3. Ключ шифрования подключений:
   `uv run --project backend python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`
   → `CREDENTIALS_KEY`.
4. ```bash
   docker compose up -d postgres redis rabbitmq
   docker compose run --rm migrate
   docker compose --profile app up -d --build     # сайт: http://localhost:8080
   ```

Бэкенд без Docker (для отладки): `cd backend && uv sync && uv run uvicorn allautimize.main:create_app --factory --port 5003`,
фронт тогда — `API_TARGET=http://localhost:5003 npm run dev`.

## Проверки

```bash
bash scripts/dev/check.sh          # всё; back — только бэкенд, front — только фронт
```

Бэкенд: pre-commit (black, isort, flake8, mypy) только по изменённым относительно `origin/development` файлам и
`unittest`. Фронт: eslint, vitest, `tsc -b` + сборка. Печатает OK/FAIL и хвост ошибки, полные логи — `.dev-logs/`.
`pre-commit --all-files` не запускать: в старых файлах есть долг isort/mypy, он «починит» чужой код.

## Порядок работы

- Ветка разработки — `development`, в `main` — только через merge request, который создаёт владелец. Без force-push.
- Conventional Commits (`feat:`, `fix:` …), сообщения по-русски.
- Изменение API: `openapi.yaml` → `npm run gen:api` → модели → сервис → ручка → DI. Миграции — только новые файлы.
- Версии — `MAJOR.MINOR.PATCH`: первое число — крупные изменения, второе — средние, третье — мелкие изменения
  и исправления. При увеличении старшего числа младшие обнуляются: `0.21.1 → 1.0.0`, `0.21.1 → 0.22.0`,
  `0.21.0 → 0.21.1`. Версия продукта независима от версии API-контракта и версий блоков.
- Каждая выкладка — новый номер и запись сверху в `frontend/src/site/changelog.ts`; подробное правило — `CLAUDE.md` §10.1.
- Секреты не в git: `.env`, `backend/.env` и `docker-compose.override.yml` перечислены в `.gitignore`.

## Секреты и окружение

В репозитории секретов нет. `.env`, `backend/.env` и локальный `docker-compose.override.yml` перечислены в `.gitignore`.

Для локального запуска скопируйте `.env.example` → `.env` и `backend/.env.example` → `backend/.env`, заполните своими
тестовыми значениями (пароли БД, тестовый бот входа, свой `CREDENTIALS_KEY`). Серверные `.env`, `CREDENTIALS_KEY`
и резервные копии храните вне репозитория и отдельно друг от друга.
