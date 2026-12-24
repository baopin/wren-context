#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
umask 077
dc=(docker compose --env-file .env -f compose.yaml)
action=${1:-status}
if [[ "$action" == init ]]; then
    if [[ ! -e .env && ! -L .env ]]; then
        (set -o noclobber; cat .env.example >.env)
    fi
    echo 'Review .env before running prepare. No state has been created.'
    exit 0
fi
[[ -f .env ]] || { echo 'Run bash scripts/ops.sh init first.' >&2; exit 2; }
case "$action" in
    prepare|check|doctor|backup|restore)
        python3 scripts/ops.py "$@" ;;
    install)
        [[ $# == 1 || ( $# == 2 && "$2" == --offline ) ]] || { echo 'Usage: install [--offline]' >&2; exit 2; }
        python3 scripts/ops.py preinstall
        if [[ "${2:-}" == --offline ]]; then
            image=$("${dc[@]}" config --images)
            docker image inspect "$image" >/dev/null
            docker run --rm --pull never --network none --user 1000:1000 --entrypoint sh "$image" \
                -c 'test -x scripts/python && test -r scripts/health.py && test -r scripts/container.py && test -r scripts/backup.py' || {
                echo 'Incompatible offline image. Verify the image ID and bundled management scripts.' >&2
                exit 2
            }
        else
            image=$("${dc[@]}" config --images)
            if docker image inspect "$image" >/dev/null 2>&1; then
                echo 'Image tag already exists. Choose a new tag or use install --offline for a verified image.' >&2
                exit 2
            fi
            "${dc[@]}" build ui
        fi
        python3 scripts/ops.py prepare
        exec bash scripts/ops.sh up ;;
    build)
        python3 scripts/ops.py check
        "${dc[@]}" build ui ;;
    up|start)
        python3 scripts/ops.py check
        "${dc[@]}" up -d --no-build --pull never --wait --wait-timeout 90 ui
        "${dc[@]}" exec -T ui ./scripts/python scripts/health.py ;;
    restart)
        python3 scripts/ops.py check
        "${dc[@]}" stop ui
        exec bash scripts/ops.sh up ;;
    stop) "${dc[@]}" stop ui ;;
    status)
        "${dc[@]}" ps -a
        "${dc[@]}" exec -T ui ./scripts/python scripts/health.py ;;
    logs) "${dc[@]}" logs --tail 60 ui ;;
    *) echo "Usage: bash scripts/ops.sh init|doctor|install [--offline]|prepare|check|build|up|start|stop|restart|status|logs|backup|restore ARCHIVE NEW_ROOT" >&2; exit 2 ;;
esac
