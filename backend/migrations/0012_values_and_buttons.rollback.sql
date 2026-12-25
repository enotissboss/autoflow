DELETE FROM execution_waits WHERE kind = 'telegram_callback';
ALTER TABLE execution_waits DROP CONSTRAINT execution_waits_kind_check;
ALTER TABLE execution_waits ADD CONSTRAINT execution_waits_kind_check
    CHECK (kind IN ('telegram_message', 'telegram_reaction', 'timer'));
DROP TABLE automation_values;
