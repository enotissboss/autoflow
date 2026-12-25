-- Групповые автоматизации становятся личными у тех, кто их создал; подключения групп удаляются.
ALTER TABLE audit_log DROP CONSTRAINT audit_log_group_fk;
DELETE FROM credentials WHERE group_id IS NOT NULL;
ALTER TABLE credentials DROP COLUMN group_id;
DROP INDEX automations_group_idx;
ALTER TABLE automations DROP COLUMN group_id;
DROP TABLE group_invites;
DROP TABLE group_members;
DROP TABLE groups;
