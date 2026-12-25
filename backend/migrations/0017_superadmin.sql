-- depends: 0016_recent_automations
-- ТЗ «удобство», п. 2: главный владелец сервиса (superadmin, ровно один) назначает администраторов
-- и может передать главное владение другому администратору — с его согласия (superadmin_offer).

ALTER TABLE users DROP CONSTRAINT users_role_check;
ALTER TABLE users ADD CONSTRAINT users_role_check CHECK (role IN ('user', 'admin', 'superadmin'));
CREATE UNIQUE INDEX users_one_superadmin ON users (role) WHERE role = 'superadmin';

ALTER TABLE users ADD COLUMN superadmin_offer boolean NOT NULL DEFAULT false;

-- Главный владелец — самый первый активный администратор.
UPDATE users SET role = 'superadmin'
WHERE id = (SELECT id FROM users WHERE role = 'admin' AND status = 'active' ORDER BY created_at, id LIMIT 1);
