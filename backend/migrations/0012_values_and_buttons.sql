-- depends: 0011_timer_waits
-- ТЗ «блоки редактора», этап Д.
-- 1) «Запомнить / Взять значение»: значения автоматизации между запусками (счётчики, последний
--    ответ). Писатель — executor; прибавление атомарное (UPDATE … value + n), две реплики executor
--    не теряют шаги счётчика.
-- 2) «Вопрос с кнопками»: ожидание нажатия кнопки — вид telegram_callback.

CREATE TABLE automation_values (
    automation_id uuid        NOT NULL REFERENCES automations (id) ON DELETE CASCADE,
    key           text        NOT NULL CHECK (length(key) BETWEEN 1 AND 100),
    value         text        NOT NULL DEFAULT '' CHECK (length(value) <= 4000),
    updated_at    timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (automation_id, key)
);

ALTER TABLE execution_waits DROP CONSTRAINT execution_waits_kind_check;
ALTER TABLE execution_waits ADD CONSTRAINT execution_waits_kind_check
    CHECK (kind IN ('telegram_message', 'telegram_reaction', 'telegram_callback', 'timer'));
