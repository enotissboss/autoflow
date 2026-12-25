-- depends: 0001_users
-- Автоматизации: черновик схемы и указатели на опубликованные версии.
-- Мягкое удаление: deleted_at. Писатель таблицы — API.

CREATE TABLE automations (
    id                 uuid        PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_id           uuid        NOT NULL REFERENCES users (id),
    name               text        NOT NULL,
    description        text        NOT NULL DEFAULT '',
    status             text        NOT NULL DEFAULT 'inactive'
                                   CHECK (status IN ('inactive', 'active')),
    -- Черновик. revision растёт на каждое сохранение: PUT /draft с устаревшей ревизией → 409.
    draft_graph        jsonb       NOT NULL
                                   DEFAULT '{"schema_version": 1, "nodes": [], "edges": []}',
    draft_revision     integer     NOT NULL DEFAULT 0,
    draft_updated_at   timestamptz NOT NULL DEFAULT now(),
    -- Версия, которая работает сейчас (null — не включалась).
    active_version     integer,
    -- Последняя опубликованная версия (null — не публиковалась).
    latest_version     integer,
    -- draft_revision, из которой опубликована latest_version: has_unpublished_changes.
    published_revision integer,
    created_at         timestamptz NOT NULL DEFAULT now(),
    updated_at         timestamptz NOT NULL DEFAULT now(),
    deleted_at         timestamptz
);

-- Список автоматизаций пользователя, свежие сверху.
CREATE INDEX automations_owner_updated_at_idx
    ON automations (owner_id, updated_at DESC)
    WHERE deleted_at IS NULL;

-- Сверка executor: все включённые автоматизации.
CREATE INDEX automations_active_idx
    ON automations (id)
    WHERE status = 'active' AND deleted_at IS NULL;
