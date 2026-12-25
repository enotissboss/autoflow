UPDATE users SET role = 'admin' WHERE role = 'superadmin';
ALTER TABLE users DROP COLUMN superadmin_offer;
DROP INDEX users_one_superadmin;
ALTER TABLE users DROP CONSTRAINT users_role_check;
ALTER TABLE users ADD CONSTRAINT users_role_check CHECK (role IN ('user', 'admin'));
