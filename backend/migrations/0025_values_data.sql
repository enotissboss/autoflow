-- depends: 0024_step_summary
-- Хранилище по ключу (TZ-controls, этап 3): «Список», «Есть в списке», «Уже было?», «Запись».
-- Значение — jsonb (список строк, объект, отметки «уже было» со сроком), до 64 КБ (проверяет
-- executor). expires_at — срок хранения ключа (NULL — бессрочно); просроченный ключ читается как
-- пустой, очистка удаляет его раз в сутки. Старые «Запомнить / Взять значение» пишут value, data
-- не трогают.

ALTER TABLE automation_values ADD COLUMN data jsonb;
ALTER TABLE automation_values ADD COLUMN expires_at timestamptz;
CREATE INDEX automation_values_expires_idx ON automation_values (expires_at)
    WHERE expires_at IS NOT NULL;
