#!/usr/bin/env bash
# Поднять стенд приёмки: CA + сертификат мока, ключ шифрования, образ, контейнеры.
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p certs
# Хосты мока; сертификат выпускается заново, если в старом нет новых хостов (этап 22 — обозреватели).
SAN="DNS:api.telegram.org,DNS:oauth2.googleapis.com,DNS:sheets.googleapis.com,DNS:openrouter.ai"
SAN="$SAN,DNS:apilist.tronscanapi.com,DNS:api.trongrid.io,DNS:api.etherscan.io,DNS:blockchain.info"
if [ ! -f certs/ca.crt ] || ! grep -qF "$SAN" certs/san.ext 2>/dev/null; then
  rm -f certs/*
  openssl req -x509 -newkey rsa:2048 -nodes -days 30 -subj "/CN=AutoFlow stand CA" \
    -keyout certs/ca.key -out certs/ca.crt 2>/dev/null
  openssl req -newkey rsa:2048 -nodes -subj "/CN=mock" -keyout certs/mock.key -out certs/mock.csr 2>/dev/null
  printf "subjectAltName=%s\n" "$SAN" > certs/san.ext
  openssl x509 -req -in certs/mock.csr -CA certs/ca.crt -CAkey certs/ca.key -CAcreateserial -days 30 \
    -extfile certs/san.ext -out certs/mock.crt 2>/dev/null
  chmod 644 certs/mock.key
fi
grep -q '^CREDENTIALS_KEY=' stand.env || \
  echo "CREDENTIALS_KEY=$(docker run --rm --entrypoint python allautomize-backend:latest -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())')" >> stand.env
docker build -q -t afaccept-app . >/dev/null
docker build -q -t afaccept-browser -f Dockerfile.browser . >/dev/null
# На свежих томах RabbitMQ может не успеть стать healthy с первого раза — повторяем.
for attempt in 1 2 3; do
  docker compose up -d >/dev/null 2>&1 && exit 0
  echo "docker compose up: попытка $attempt не удалась, повтор" >&2
  sleep 10
done
docker compose up -d
