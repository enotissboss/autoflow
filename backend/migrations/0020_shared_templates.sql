-- depends: 0019_multi_trigger
-- Шаблон по ссылке (ТЗ «удобство», этап 6): снимок схемы без подключений, копию создаёт любой
-- вошедший по ссылке /t/<token>. Одна действующая ссылка на автоматизацию; отключённая не работает.

CREATE TABLE shared_templates (
    token         text        PRIMARY KEY,
    automation_id uuid        NOT NULL REFERENCES automations (id) ON DELETE CASCADE,
    created_by    uuid        NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    name          text        NOT NULL,
    description   text        NOT NULL DEFAULT '',
    graph         jsonb       NOT NULL,
    copies        integer     NOT NULL DEFAULT 0,
    created_at    timestamptz NOT NULL DEFAULT now(),
    updated_at    timestamptz NOT NULL DEFAULT now(),
    revoked_at    timestamptz
);

CREATE UNIQUE INDEX shared_templates_active_idx ON shared_templates (automation_id)
    WHERE revoked_at IS NULL;
