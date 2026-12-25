-- depends: 0006_execution_steps
-- Р2: один бот — одно подключение во всём сервисе. secret_hash — SHA-256 токена бота
-- (сам токен хранится только зашифрованным). У старых строк хэш пустой: его заполняет API
-- при старте (CredentialService.backfill_secret_hashes); дубликаты среди старых строк
-- остаются без хэша и пишутся в лог.

ALTER TABLE credentials ADD COLUMN secret_hash text;

CREATE UNIQUE INDEX credentials_secret_hash_uq
    ON credentials (secret_hash)
    WHERE deleted_at IS NULL AND secret_hash IS NOT NULL;
