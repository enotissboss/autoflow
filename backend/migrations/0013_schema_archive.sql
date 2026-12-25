-- depends: 0012_values_and_buttons
-- ТЗ «многопользовательский режим», этап 1: удаление насовсем и архив схем.
-- Удалили автоматизацию → версии, запуски с шагами, ожидания, значения и расходы ИИ по ней удаляются
-- насовсем, а последний черновик, имя и описание уходят в schema_archive. Архив видят только
-- администраторы; хранится бессрочно, удалить из него можно только вручную (с записью в audit_log).
-- Подключения в архивной схеме не хранятся: id подключения убирается из настроек блока,
-- а тип и имя подключения записываются в credentials.

CREATE TABLE schema_archive (
    id                   uuid        PRIMARY KEY DEFAULT gen_random_uuid(),
    -- Какой автоматизацией была схема (самой автоматизации уже нет).
    source_automation_id uuid        NOT NULL,
    name                 text        NOT NULL,
    description          text        NOT NULL DEFAULT '',
    graph                jsonb       NOT NULL,
    -- [{node_id, field, type, name}] — какие подключения стояли в блоках.
    credentials          jsonb       NOT NULL DEFAULT '[]',
    owner_id             uuid        REFERENCES users (id) ON DELETE SET NULL,
    owner_name           text        NOT NULL DEFAULT '',
    -- Группа, в которой была автоматизация (null — личная).
    group_name           text,
    -- Что удалили: саму автоматизацию, группу или пользователя.
    reason               text        NOT NULL CHECK (reason IN ('automation', 'group', 'user', 'legacy')),
    deleted_by           uuid        REFERENCES users (id) ON DELETE SET NULL,
    deleted_by_name      text        NOT NULL DEFAULT '',
    created_at           timestamptz NOT NULL,
    deleted_at           timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX schema_archive_deleted_idx ON schema_archive (deleted_at DESC);

-- Журнал действий (видят владелец группы и администратор). Значений секретов здесь нет.
CREATE TABLE audit_log (
    id          bigint      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at  timestamptz NOT NULL DEFAULT now(),
    actor_id    uuid        REFERENCES users (id) ON DELETE SET NULL,
    actor_name  text        NOT NULL DEFAULT '',
    -- Группа, к которой относится действие (внешний ключ — в миграции групп).
    group_id    uuid,
    action      text        NOT NULL,
    object_type text        NOT NULL,
    object_id   text        NOT NULL,
    details     jsonb       NOT NULL DEFAULT '{}'
);

CREATE INDEX audit_log_group_idx ON audit_log (group_id, created_at DESC);
CREATE INDEX audit_log_created_idx ON audit_log (created_at DESC);

-- Схема без id подключений: из настроек каждого блока убираются значения, равные id подключения.
CREATE FUNCTION archive_strip_credentials(g jsonb) RETURNS jsonb LANGUAGE sql STABLE AS $$
    SELECT jsonb_set(g, '{nodes}', coalesce((
        SELECT jsonb_agg(
            CASE WHEN jsonb_typeof(n -> 'settings') = 'object' THEN jsonb_set(n, '{settings}', (
                SELECT coalesce(jsonb_object_agg(s.key, s.value), '{}'::jsonb)
                FROM jsonb_each(n -> 'settings') s
                WHERE NOT EXISTS (SELECT 1 FROM credentials c WHERE c.id::text = s.value #>> '{}')
            )) ELSE n END
            ORDER BY t.i)
        FROM jsonb_array_elements(coalesce(g -> 'nodes', '[]'::jsonb)) WITH ORDINALITY AS t(n, i)
    ), '[]'::jsonb))
$$;

-- Какие подключения стояли в блоках схемы: [{node_id, field, type, name}].
CREATE FUNCTION archive_credentials(g jsonb) RETURNS jsonb LANGUAGE sql STABLE AS $$
    SELECT coalesce(jsonb_agg(jsonb_build_object(
        'node_id', n ->> 'id', 'field', s.key, 'type', c.type, 'name', c.name)), '[]'::jsonb)
    FROM jsonb_array_elements(coalesce(g -> 'nodes', '[]'::jsonb)) AS n
    CROSS JOIN LATERAL jsonb_each(CASE WHEN jsonb_typeof(n -> 'settings') = 'object'
                                       THEN n -> 'settings' ELSE '{}'::jsonb END) AS s
    JOIN credentials c ON c.id::text = s.value #>> '{}'
$$;

-- Положить схему автоматизации в архив. Удаление данных — отдельно (purge_automation).
CREATE FUNCTION archive_automation(p_id uuid, p_reason text, p_by uuid, p_group_name text)
RETURNS uuid LANGUAGE sql AS $$
    INSERT INTO schema_archive (source_automation_id, name, description, graph, credentials,
                                owner_id, owner_name, group_name, reason, deleted_by,
                                deleted_by_name, created_at, deleted_at)
    SELECT a.id, a.name, a.description, archive_strip_credentials(a.draft_graph),
           archive_credentials(a.draft_graph), a.owner_id, u.name, p_group_name, p_reason, p_by,
           coalesce(b.name, ''), a.created_at, coalesce(a.deleted_at, now())
    FROM automations a
    JOIN users u ON u.id = a.owner_id
    LEFT JOIN users b ON b.id = p_by
    WHERE a.id = p_id
    RETURNING id
$$;

-- Удалить автоматизацию со всей историей насовсем (схема уже в архиве).
CREATE FUNCTION purge_automation(p_id uuid) RETURNS void LANGUAGE sql AS $$
    DELETE FROM ai_usage WHERE automation_id = p_id;
    DELETE FROM executions WHERE automation_id = p_id;  -- шаги и ожидания — каскадом
    DELETE FROM automation_values WHERE automation_id = p_id;
    DELETE FROM automation_versions WHERE automation_id = p_id;
    DELETE FROM automations WHERE id = p_id;
$$;

-- Раньше удаление было мягким: такие автоматизации переносим в архив и чистим.
SELECT archive_automation(id, 'legacy', NULL, NULL) FROM automations WHERE deleted_at IS NOT NULL;
SELECT purge_automation(id) FROM automations WHERE deleted_at IS NOT NULL;
