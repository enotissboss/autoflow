#!/usr/bin/env bash
# Все проверки перед коммитом. Печатает одну строку на шаг; при ошибке — хвост лога шага.
# Запуск из корня репозитория: bash scripts/dev/check.sh [back|front]   (без аргумента — всё)
set -uo pipefail
cd "$(dirname "$0")/../.."
LOG=.dev-logs; mkdir -p "$LOG"; fail=0
step() {  # step <имя> <папка> <команда...>
  local name=$1 dir=$2; shift 2
  if (cd "$dir" && "$@") >"$LOG/$name.log" 2>&1; then echo "OK   $name"
  else echo "FAIL $name  (полный лог: .dev-logs/$name.log)"; tail -n 25 "$LOG/$name.log" | sed 's/^/     /'; fail=1; fi
}
what=${1:-all}
if [ "$what" != front ]; then
  # только файлы, изменённые относительно origin/development (старый долг: isort task_send.py, mypy blocks/base.py)
  mapfile -t files < <( { git diff --name-only origin/development; git ls-files -o --exclude-standard; } | sort -u | grep -v "^\.dev-logs/" | sed 's|^|../|')
  # Известный долг mypy (blocks/base.py, _lru_cache_wrapper) не считаем: падаем, только если есть другие ошибки или хуки.
  precommit() {
    uv run pre-commit run --config ../.pre-commit-config.yaml --files "$@" && return 0
    uv run pre-commit run --config ../.pre-commit-config.yaml --files "$@" > ../.dev-logs/pc2.log 2>&1 && return 0
    ! grep -E '^[^ ].*Failed$' ../.dev-logs/pc2.log | grep -qv '^mypy' &&
      ! grep -E 'error:' ../.dev-logs/pc2.log | grep -qvE 'blocks.base\.py:[0-9]+: error: Argument 1 to "__call__" of "_lru_cache_wrapper"'
  }
  [ ${#files[@]} -gt 0 ] && step pre-commit backend precommit "${files[@]}"
  step backend-tests backend uv run python -m unittest discover -s tests
fi
if [ "$what" != back ]; then
  step front-lint frontend npm run -s lint
  step front-tests frontend npx vitest run --reporter=dot
  step front-build frontend npm run -s build   # tsc -b (typecheck) + vite build
fi
exit $fail
