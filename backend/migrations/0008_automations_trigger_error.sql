-- depends: 0007_credentials_secret_hash
-- Р6: почему триггер включённой автоматизации не работает («бота опрашивает другая программа»,
-- «токен отозван»). Пишет только executor (отдельные колонки, CLAUDE.md §3), API показывает.
-- Очищается после успешного опроса.

ALTER TABLE automations ADD COLUMN trigger_error text;
ALTER TABLE automations ADD COLUMN trigger_error_at timestamptz;
