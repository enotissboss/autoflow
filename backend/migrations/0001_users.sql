-- Пользователи сайта. Вход — через бота входа (этап 3), пароля нет.
-- Писатель таблицы — API (CLAUDE.md §3).

CREATE TABLE users (
    id            uuid        PRIMARY KEY DEFAULT gen_random_uuid(),
    telegram_id   bigint      NOT NULL UNIQUE,
    username      text,
    name          text        NOT NULL,
    role          text        NOT NULL DEFAULT 'user'
                              CHECK (role IN ('user', 'admin')),
    status        text        NOT NULL DEFAULT 'pending'
                              CHECK (status IN ('pending', 'active', 'blocked')),
    created_at    timestamptz NOT NULL DEFAULT now(),
    last_login_at timestamptz,
    -- Когда и кто из администраторов одобрил или заблокировал пользователя.
    decided_at    timestamptz,
    decided_by    uuid        REFERENCES users (id) ON DELETE SET NULL
);

-- Страница /admin/users: фильтр по статусу, новые сверху.
CREATE INDEX users_status_created_at_idx ON users (status, created_at DESC);
