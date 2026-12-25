-- depends: 0005_executions
-- Шаги запуска: по строке на выполненный узел. Писатель таблицы — executor.
-- (execution_id, node_id) уникальны: при повторной доставке сообщения шаг перезаписывается,
-- а не дублируется.

CREATE TABLE execution_steps (
    id           bigint      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    execution_id uuid        NOT NULL REFERENCES executions (id) ON DELETE CASCADE,
    node_id      text        NOT NULL,
    block_type   text        NOT NULL,
    status       text        NOT NULL CHECK (status IN ('success', 'failed', 'skipped')),
    -- По какому выходу пошли дальше.
    port         text,
    -- Настройки после подстановки шаблонов, без секретов.
    input        jsonb,
    output       jsonb,
    error        text,
    attempts     integer     NOT NULL DEFAULT 1 CHECK (attempts > 0),
    started_at   timestamptz NOT NULL DEFAULT now(),
    duration_ms  integer     NOT NULL DEFAULT 0,
    UNIQUE (execution_id, node_id)
);
