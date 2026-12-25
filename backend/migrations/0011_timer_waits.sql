-- depends: 0010_ai_usage
-- Блок «Пауза» (ТЗ «блоки редактора», этап Г): ожидание без события — только срок. Вид ожидания
-- timer, бота нет (credential_id пуст). Telegram-ожидания работают как раньше.

ALTER TABLE execution_waits DROP CONSTRAINT execution_waits_kind_check;
ALTER TABLE execution_waits ADD CONSTRAINT execution_waits_kind_check
    CHECK (kind IN ('telegram_message', 'telegram_reaction', 'timer'));
ALTER TABLE execution_waits ALTER COLUMN credential_id DROP NOT NULL;
ALTER TABLE execution_waits ADD CONSTRAINT execution_waits_credential_check
    CHECK (kind = 'timer' OR credential_id IS NOT NULL);
