-- depends: 0020_shared_templates
-- Собеседники ботов и аккаунтов Telegram (ТЗ «интеграции», п. 1): кого видел слушатель. Бот не находит
-- людей по @username — ищем здесь; private = человек писал в личку (боту можно писать ему первым).

CREATE TABLE telegram_peers (
    credential_id uuid        NOT NULL REFERENCES credentials (id) ON DELETE CASCADE,
    user_id       bigint      NOT NULL,
    username      text        NOT NULL DEFAULT '',
    first_name    text        NOT NULL DEFAULT '',
    private       boolean     NOT NULL DEFAULT false,
    last_seen     timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (credential_id, user_id)
);

CREATE INDEX telegram_peers_username_idx ON telegram_peers (credential_id, lower(username))
    WHERE username <> '';
