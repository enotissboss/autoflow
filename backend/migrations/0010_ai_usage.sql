-- depends: 0009_execution_waits
-- Расходы на ИИ: строка на каждый ответ модели блоку «Запрос к ИИ». Писатель таблицы — executor.
-- Нужна для «потрачено автоматизациями» на карточке подключения OpenRouter: сумма за месяц
-- и по автоматизациям. Без внешних ключей на executions: история запусков чистится через 30 дней,
-- а расходы месяца должны остаться.

CREATE TABLE ai_usage (
    id            bigint        GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    owner_id      uuid          NOT NULL,
    -- Подключение OpenRouter, с ключа которого оплачен запрос.
    credential_id uuid          NOT NULL,
    automation_id uuid          NOT NULL,
    execution_id  uuid          NOT NULL,
    node_id       text          NOT NULL,
    model         text          NOT NULL,
    tokens        integer       NOT NULL DEFAULT 0,
    -- Стоимость в долларах (кредитах OpenRouter); null — OpenRouter не сообщил стоимость.
    cost          numeric(14, 8),
    is_test       boolean       NOT NULL DEFAULT false,
    created_at    timestamptz   NOT NULL DEFAULT now()
);

-- Расходы подключения за период.
CREATE INDEX ai_usage_credential_created_at_idx ON ai_usage (credential_id, created_at);
