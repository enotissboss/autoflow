DROP TABLE execution_waits;
UPDATE execution_steps SET status = 'failed', error = 'Ожидание отменено' WHERE status = 'waiting';
ALTER TABLE execution_steps DROP CONSTRAINT execution_steps_status_check;
ALTER TABLE execution_steps ADD CONSTRAINT execution_steps_status_check
    CHECK (status IN ('success', 'failed', 'skipped'));
