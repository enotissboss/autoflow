# AutoFlow — frontend

Vite + React + TypeScript (strict), React Router, TanStack Query, openapi-fetch / openapi-typescript,
React Flow (`@xyflow/react`), `@rjsf/core`, Mantine. Контракт: `frontend_contract/openapi.yaml` (v0.2).

## Запуск

```bash
npm ci
npm run gen:api   # после каждого изменения frontend_contract/openapi.yaml
npm run mock      # Prism на :4010
npm run dev       # http://localhost:5173
```

Проверки: `npm run build`, `npm run lint`, `npm test`.

## Mock-сценарии

В dev-режиме слева внизу есть кнопка **mock**. Она добавляет заголовок `Prefer` к запросам и
позволяет проверить ветки без бэкенда:

- `GET /auth/me`: active / admin / pending / blocked / нет сессии (401);
- `POST /auth/telegram/poll`: waiting / confirmed_active / confirmed_pending / expired;
- ошибка при загрузке (GET) и при изменениях (POST/PUT/DELETE): 403, 404, 409, 422, 429.

Выбор хранится в `localStorage` и в production-сборку не попадает.

## Что где

- `src/api/` — единственное место связи с бэком: клиент, `ApiError`, хуки в `queries/`.
  Глобально (в `src/app/queryClient.ts`): 401 → `/login`, 403 → перезапрос `me`, 429 и 5xx → toast.
- `src/features/flow-editor/` — холст, палитра, конвертация React Flow ⇄ `Graph`, автосохранение.
- `src/features/block-settings/` — форма настроек узла по `settings_schema`, выбор подключения, «Вставить данные».
- `src/features/execution-view/` — шаги запуска и подсветка узлов.

Ручки с `x-release: later` (`validate`, список версий, `restore`, `PATCH /credentials`) не используются.
