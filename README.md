# AutoFlow

Сервис автоматизаций для Telegram, Google Таблиц, почты и CRM — без кода: схема собирается из блоков в редакторе,
работает по расписанию и по событиям. Совместная правка, группы, «Помощь ИИ», шаблоны по ссылке.

- **Разработчику** — [docs/DEVELOPER.md](docs/DEVELOPER.md): структура, локальный запуск, проверки.
- **Эксплуатация** — [docs/operations.md](docs/operations.md): запуск, обновление, бэкапы, HTTPS.
- **Правила кода** — [CLAUDE.md](CLAUDE.md).
- **Контракт API** — [frontend/frontend_contract/openapi.yaml](frontend/frontend_contract/openapi.yaml).
- **Версии** — `frontend/src/site/changelog.ts` (на сайте `/changelog`).

Быстрый старт фронта на моках: `cd frontend && npm ci && npm run gen:api && npm run mock` и в другом терминале
`npm run dev`. Весь сервис в Docker — в руководстве разработчика.
