-- depends: 0021_telegram_peers
-- Блоки «Крипто»: состояние узла между запусками автоматизации — например, до какого перевода блок
-- «Переводы кошелька» уже проверил («только новые с прошлого запуска»). Писатель — executor: сохраняет
-- после успешного запуска (или паузы); упавший запуск курсор не двигает, тестовые запуски только читают.
-- Форма state задаётся блоком.

CREATE TABLE node_state (
    automation_id uuid        NOT NULL REFERENCES automations (id) ON DELETE CASCADE,
    node_id       text        NOT NULL,
    state         jsonb       NOT NULL,
    updated_at    timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (automation_id, node_id)
);
