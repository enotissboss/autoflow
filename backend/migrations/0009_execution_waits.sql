-- depends: 0008_automations_trigger_error
-- Р7–Р9: блоки «Ждать сообщение» / «Ждать реакцию» приостанавливают запуск. Шаг и запуск — в статусе
-- waiting, подписка на событие — строка execution_waits (писатель — executor). Подходящее событие из
-- Telegram или истёкший срок удаляют строку, сохраняют шаг и ставят запуск обратно в очередь.

ALTER TABLE execution_steps DROP CONSTRAINT execution_steps_status_check;
ALTER TABLE execution_steps ADD CONSTRAINT execution_steps_status_check
    CHECK (status IN ('success', 'failed', 'skipped', 'waiting'));

CREATE TABLE execution_waits (
    id            uuid        PRIMARY KEY DEFAULT gen_random_uuid(),
    execution_id  uuid        NOT NULL REFERENCES executions (id) ON DELETE CASCADE,
    node_id       text        NOT NULL,
    -- Блок узла: он решает, подходит ли событие, и даёт выход по сроку.
    block_type    text        NOT NULL,
    block_version integer     NOT NULL,
    -- Настройки узла после подстановки шаблонов.
    settings      jsonb       NOT NULL,
    -- Источник события: telegram_message / telegram_reaction.
    kind          text        NOT NULL CHECK (kind IN ('telegram_message', 'telegram_reaction')),
    -- Бот, обновления которого ждём, и владелец автоматизации (токен ищется только у него).
    credential_id uuid        NOT NULL,
    owner_id      uuid        NOT NULL,
    deadline      timestamptz NOT NULL,
    created_at    timestamptz NOT NULL DEFAULT now(),
    UNIQUE (execution_id, node_id)
);

CREATE INDEX execution_waits_credential_idx ON execution_waits (credential_id);
CREATE INDEX execution_waits_deadline_idx ON execution_waits (deadline);
