#!/usr/bin/env bash
# Приёмка (этапы 14, 22, «Сайты» 0.16.0) на чистом стенде: отдельный compose-проект «afaccept» в STAND_DIR со своими
# Postgres/Redis/RabbitMQ (порты не публикуются), мок Telegram/Google/OpenRouter и обозревателей
# блокчейнов вместо настоящих. Эталоны стартовой версии — acceptance_crypto.py.
# Боевой стек не трогается. Нужны собранные образы allautomize-backend и allautomize-browser
# (docker compose build backend browser).
#
# Запуск из папки проекта:  bash scripts/acceptance/run.sh   (STAND_DIR=/tmp/af-accept)
set -euo pipefail
export MSYS_NO_PATHCONV=1   # Git Bash на Windows: не переписывать пути /stand/… внутри контейнера
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
STAND_DIR="${STAND_DIR:-/tmp/af-accept}"

mkdir -p "$STAND_DIR"
cp "$ROOT"/scripts/acceptance/{Dockerfile,compose.yaml,setup.sh,mock.py,acceptance.py,acceptance_lib.py,control.py,acceptance_crypto.py,acceptance_browser.py,acceptance_browser_down.py,Dockerfile.browser} "$STAND_DIR"/
[ -f "$STAND_DIR/stand.env" ] || cp "$ROOT/scripts/acceptance/stand.env.example" "$STAND_DIR/stand.env"
rm -rf "$STAND_DIR/code" && mkdir -p "$STAND_DIR/code"
cp -r "$ROOT/backend/allautimize" "$ROOT/backend/migrations" "$STAND_DIR/code/"

cd "$STAND_DIR"
docker compose down -v >/dev/null 2>&1 || true   # чистый стенд: новые БД и очереди
bash setup.sh
sleep 30
run() { docker compose run --rm --no-deps -T -e PYTHONPATH=/app:/stand -v "$STAND_DIR":/stand:ro backend python "/stand/$1"; }
status=0
run acceptance.py | grep -E '^(OK|FAIL)' || status=1
run control.py | grep -E '^(OK|FAIL)' || status=1
run acceptance_crypto.py | grep -E '^(OK|FAIL)' || status=1
run acceptance_browser.py | grep -E '^(OK|FAIL)' || status=1
# Значение со «Скрыть значение в истории» не попадает в логи executor и browser.
leaks=$(docker compose logs executor browser 2>&1 | grep -c 'Пароль-777' || true)
[ "$leaks" = 0 ] && echo "OK   Скрытое значение не попало в логи" || { echo "FAIL Скрытое значение в логах: $leaks"; status=1; }
docker compose stop browser >/dev/null 2>&1
run acceptance_browser_down.py | grep -E '^(OK|FAIL)' || status=1
docker compose start browser >/dev/null 2>&1
echo "Ошибок в логах executor: $(docker compose logs executor 2>&1 | grep -c Traceback || true)"
echo "Ошибок в логах browser: $(docker compose logs browser 2>&1 | grep -c Traceback || true)"
echo "Остановить стенд: cd $STAND_DIR && docker compose down -v"
exit $status
