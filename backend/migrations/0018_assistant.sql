-- depends: 0017_superadmin
-- ТЗ «удобство», п. 6: «Помощь ИИ» в редакторе. История чата — своя у каждой пары «человек +
-- автоматизация», живёт 30 дней (старые сообщения чистит сам сервис). Файлы запросов не хранятся.

CREATE TABLE assistant_messages (
    id            bigint      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    automation_id uuid        NOT NULL REFERENCES automations (id) ON DELETE CASCADE,
    user_id       uuid        NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    role          text        NOT NULL CHECK (role IN ('user', 'assistant')),
    content       text        NOT NULL,
    -- Предложенная схема (у ответа ИИ), уже проверенная сервером.
    graph         jsonb,
    -- Имена приложенных файлов (у вопроса).
    attachments   jsonb       NOT NULL DEFAULT '[]',
    cost          numeric(14, 8),
    created_at    timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX assistant_messages_chat_idx ON assistant_messages (automation_id, user_id, id);
