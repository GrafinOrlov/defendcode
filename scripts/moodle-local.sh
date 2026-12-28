#!/bin/sh
set -eu

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)

if [ ! -f "$ROOT/.local/moodle/stack.env" ]; then
    echo 'Сначала: python3 scripts/prepare_moodle_local.py' >&2
    exit 1
fi

exec docker compose \
    --project-name defendcode-moodle \
    --env-file "$ROOT/.local/moodle/stack.env" \
    --file "$ROOT/infra/moodle-local/compose.yaml" \
    "$@"
