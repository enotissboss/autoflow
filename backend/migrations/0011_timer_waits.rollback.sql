DELETE FROM execution_waits WHERE kind = 'timer';
ALTER TABLE execution_waits DROP CONSTRAINT execution_waits_credential_check;
ALTER TABLE execution_waits ALTER COLUMN credential_id SET NOT NULL;
ALTER TABLE execution_waits DROP CONSTRAINT execution_waits_kind_check;
ALTER TABLE execution_waits ADD CONSTRAINT execution_waits_kind_check
    CHECK (kind IN ('telegram_message', 'telegram_reaction'));
