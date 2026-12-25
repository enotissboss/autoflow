-- Архив и журнал удаляются; удалённые насовсем данные не вернуть.
DROP FUNCTION purge_automation(uuid);
DROP FUNCTION archive_automation(uuid, text, uuid, text);
DROP FUNCTION archive_credentials(jsonb);
DROP FUNCTION archive_strip_credentials(jsonb);
DROP TABLE audit_log;
DROP TABLE schema_archive;
