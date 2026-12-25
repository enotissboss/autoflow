-- depends: 0013_schema_archive
-- ТЗ «многопользовательский режим», этап 2: группы, участники с ролями, приглашения.
-- Автоматизация с group_id — общая для группы (null — личная, как раньше).

CREATE TABLE groups (
    id               uuid        PRIMARY KEY DEFAULT gen_random_uuid(),
    name             text        NOT NULL CHECK (length(name) BETWEEN 1 AND 100),
    description      text        NOT NULL DEFAULT '' CHECK (length(description) <= 500),
    -- Владелец: у него секреты группы, только он приглашает и удаляет.
    owner_id         uuid        NOT NULL REFERENCES users (id),
    -- Кому предложена передача владения (ждёт его подтверждения).
    pending_owner_id uuid        REFERENCES users (id) ON DELETE SET NULL,
    -- Сообщать владельцу ботом о каждой публикации.
    notify_publish   boolean     NOT NULL DEFAULT true,
    created_at       timestamptz NOT NULL DEFAULT now(),
    updated_at       timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE group_members (
    group_id  uuid        NOT NULL REFERENCES groups (id) ON DELETE CASCADE,
    user_id   uuid        NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    role      text        NOT NULL CHECK (role IN ('owner', 'editor', 'viewer')),
    joined_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (group_id, user_id)
);

CREATE INDEX group_members_user_idx ON group_members (user_id);
-- Владелец у группы ровно один.
CREATE UNIQUE INDEX group_members_one_owner ON group_members (group_id) WHERE role = 'owner';

CREATE TABLE group_invites (
    id         uuid        PRIMARY KEY DEFAULT gen_random_uuid(),
    group_id   uuid        NOT NULL REFERENCES groups (id) ON DELETE CASCADE,
    -- sha256 токена из ссылки; сам токен не хранится.
    token_hash text        NOT NULL UNIQUE,
    role       text        NOT NULL CHECK (role IN ('editor', 'viewer')),
    max_uses   integer     NOT NULL DEFAULT 1 CHECK (max_uses BETWEEN 1 AND 20),
    uses       integer     NOT NULL DEFAULT 0,
    expires_at timestamptz NOT NULL,
    revoked_at timestamptz,
    created_by uuid        REFERENCES users (id) ON DELETE SET NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX group_invites_group_idx ON group_invites (group_id, created_at DESC);

ALTER TABLE automations ADD COLUMN group_id uuid REFERENCES groups (id);
CREATE INDEX automations_group_idx ON automations (group_id, updated_at DESC) WHERE group_id IS NOT NULL;

-- Подключения группы (этап 3): секреты у владельца группы, owner_id = владелец группы.
ALTER TABLE credentials ADD COLUMN group_id uuid REFERENCES groups (id);
CREATE INDEX credentials_group_idx ON credentials (group_id, type) WHERE group_id IS NOT NULL;

ALTER TABLE audit_log ADD CONSTRAINT audit_log_group_fk
    FOREIGN KEY (group_id) REFERENCES groups (id) ON DELETE SET NULL;
