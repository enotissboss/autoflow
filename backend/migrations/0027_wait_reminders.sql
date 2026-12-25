-- depends: 0026_wait_answers
-- «Если нет ответа — напомнить» у блоков ожидания (TZ-controls, этап 6): сколько напоминаний
-- осталось. Первое — в next_check_at, следующие — через check_every_s (те же колонки, что у
-- опросов «Ждать перевод»; у ожидания события они раньше были пустыми).

ALTER TABLE execution_waits ADD COLUMN reminders_left integer NOT NULL DEFAULT 0;
CREATE INDEX execution_waits_reminders_idx ON execution_waits (next_check_at)
    WHERE reminders_left > 0;
