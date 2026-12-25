-- depends: 0003_automation_versions
-- Запуски автоматизаций. Писатель таблицы — executor (CLAUDE.md §3).
-- История хранится 30 дней: очистка по started_at — этап 10.
-- Статус waiting зарезервирован под приостанавливаемые запуски (после первой версии),
-- механики ожидания пока нет, и в контракте API этого статуса нет.

CREATE TABLE executions (
    id              uuid        PRIMARY KEY DEFAULT gen_random_uuid(),
    automation_id   uuid        NOT NULL REFERENCES automations (id),
    -- Выполняемая версия. null — тестовый запуск черновика.
    version         integer,
    -- Снимок графа для тестового запуска черновика: черновик может измениться во время запуска.
    draft_graph     jsonb,
    status          text        NOT NULL DEFAULT 'queued'
                                CHECK (status IN ('queued', 'running', 'waiting', 'success', 'failed')),
    is_test         boolean     NOT NULL DEFAULT false,
    trigger_payload jsonb       NOT NULL DEFAULT '{}',
    -- Понятный текст ошибки для пользователя.
    error           text,
    started_at      timestamptz NOT NULL DEFAULT now(),
    finished_at     timestamptz,
    duration_ms     integer,
    FOREIGN KEY (automation_id, version) REFERENCES automation_versions (automation_id, version),
    CHECK (version IS NOT NULL OR draft_graph IS NOT NULL)
);

-- История запусков автоматизации, свежие сверху.
CREATE INDEX executions_automation_started_at_idx ON executions (automation_id, started_at DESC);

-- Общая история и очистка старых запусков.
CREATE INDEX executions_started_at_idx ON executions (started_at);

-- Незавершённые запуски: продолжение после перезапуска executor, закрытие зависших.
CREATE INDEX executions_unfinished_idx
    ON executions (started_at)
    WHERE status IN ('queued', 'running', 'waiting');
