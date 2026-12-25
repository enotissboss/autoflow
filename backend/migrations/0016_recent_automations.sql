-- depends: 0015_authors
-- ТЗ «удобство», п. 9: «Недавние» в меню хранятся на сервере, а не в браузере. Удалённая автоматизация
-- уходит из списка сама (каскад), чужие и недоступные отсекает запрос списка.

CREATE TABLE recent_automations (
    user_id       uuid        NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    automation_id uuid        NOT NULL REFERENCES automations (id) ON DELETE CASCADE,
    opened_at     timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (user_id, automation_id)
);

CREATE INDEX recent_automations_user_idx ON recent_automations (user_id, opened_at DESC);
