DROP TABLE transfer_claims;
DROP INDEX execution_waits_next_check_idx;
DELETE FROM execution_waits WHERE kind = 'poll';
ALTER TABLE execution_waits DROP COLUMN check_every_s;
ALTER TABLE execution_waits DROP COLUMN next_check_at;
ALTER TABLE execution_waits DROP CONSTRAINT execution_waits_credential_check;
ALTER TABLE execution_waits ADD CONSTRAINT execution_waits_credential_check
    CHECK (kind = 'timer' OR credential_id IS NOT NULL);
ALTER TABLE execution_waits DROP CONSTRAINT execution_waits_kind_check;
ALTER TABLE execution_waits ADD CONSTRAINT execution_waits_kind_check
    CHECK (kind IN ('telegram_message', 'telegram_reaction', 'telegram_callback', 'timer'));
