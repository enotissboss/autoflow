-- depends: 0014_groups
-- ТЗ «многопользовательский режим», этап 3: авторы. Кто последним менял автоматизацию и кто её
-- включил (карточка, история), кто запустил тест. Автор версии уже есть (automation_versions.created_by).

ALTER TABLE automations ADD COLUMN updated_by   uuid REFERENCES users (id) ON DELETE SET NULL;
ALTER TABLE automations ADD COLUMN activated_by uuid REFERENCES users (id) ON DELETE SET NULL;
ALTER TABLE executions  ADD COLUMN started_by   uuid REFERENCES users (id) ON DELETE SET NULL;

UPDATE automations SET updated_by = owner_id;
