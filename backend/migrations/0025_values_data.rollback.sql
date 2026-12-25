DROP INDEX automation_values_expires_idx;
ALTER TABLE automation_values DROP COLUMN expires_at;
ALTER TABLE automation_values DROP COLUMN data;
