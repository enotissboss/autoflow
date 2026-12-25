DROP INDEX credentials_secret_hash_uq;
ALTER TABLE credentials DROP COLUMN secret_hash;
