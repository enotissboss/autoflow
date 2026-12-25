-- depends: 0022_node_state
-- «Ждать перевод»: ожидание с проверкой по таймеру. Executor раз в check_every_s секунд спрашивает
-- обозреватель, пока не найдёт перевод или не выйдет срок. Подключение — ключ обозревателя
-- (у Bitcoin его нет). Найденный перевод засчитывается автоматизации один раз (transfer_claims).

ALTER TABLE execution_waits DROP CONSTRAINT execution_waits_kind_check;
ALTER TABLE execution_waits ADD CONSTRAINT execution_waits_kind_check
    CHECK (kind IN ('telegram_message', 'telegram_reaction', 'telegram_callback', 'timer', 'poll'));
ALTER TABLE execution_waits DROP CONSTRAINT execution_waits_credential_check;
ALTER TABLE execution_waits ADD CONSTRAINT execution_waits_credential_check
    CHECK (kind IN ('timer', 'poll') OR credential_id IS NOT NULL);
-- Только для kind = 'poll': когда проверять в следующий раз и как часто.
ALTER TABLE execution_waits ADD COLUMN next_check_at timestamptz;
ALTER TABLE execution_waits ADD COLUMN check_every_s integer;

CREATE INDEX execution_waits_next_check_idx ON execution_waits (next_check_at) WHERE kind = 'poll';

-- Переводы, уже засчитанные ожиданиям автоматизации: одну транзакцию нельзя засчитать двум запускам.
CREATE TABLE transfer_claims (
    automation_id uuid        NOT NULL REFERENCES automations (id) ON DELETE CASCADE,
    tx_hash       text        NOT NULL,
    execution_id  uuid        NOT NULL,
    claimed_at    timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (automation_id, tx_hash)
);
CREATE INDEX transfer_claims_claimed_at_idx ON transfer_claims (claimed_at);
