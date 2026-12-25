-- depends: 0002_automations
-- Опубликованные версии схем. Неизменяемы: executor выполняет конкретную версию (CLAUDE.md §8).
-- Писатель таблицы — API.

CREATE TABLE automation_versions (
    automation_id uuid        NOT NULL REFERENCES automations (id),
    version       integer     NOT NULL CHECK (version > 0),
    graph         jsonb       NOT NULL,
    created_at    timestamptz NOT NULL DEFAULT now(),
    created_by    uuid        NOT NULL REFERENCES users (id),
    PRIMARY KEY (automation_id, version)
);
