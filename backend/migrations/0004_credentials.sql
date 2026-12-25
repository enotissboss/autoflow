-- depends: 0001_users
-- Подключения пользователей (боты, сервисные аккаунты). Секреты — только зашифрованные (этап 6).
-- В схемах хранится только credential_id. Мягкое удаление: deleted_at. Писатель таблицы — API.

CREATE TABLE credentials (
    id             uuid        PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_id       uuid        NOT NULL REFERENCES users (id),
    type           text        NOT NULL,
    name           text        NOT NULL,
    data_encrypted bytea       NOT NULL,
    created_at     timestamptz NOT NULL DEFAULT now(),
    updated_at     timestamptz NOT NULL DEFAULT now(),
    deleted_at     timestamptz
);

-- Список подключений пользователя (и по типу — для выпадающего списка в блоке).
CREATE INDEX credentials_owner_type_idx
    ON credentials (owner_id, type)
    WHERE deleted_at IS NULL;
