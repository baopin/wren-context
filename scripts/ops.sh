#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
umask 077
dc=(docker compose --env-file .env -f compose.yaml)

build_image() {
    local proxy image
    local -a network=()
    # A build container's loopback normally points to itself. Only use host
    # networking for a loopback proxy explicitly supplied by the caller.
    local http_proxy=${http_proxy:-${HTTP_PROXY:-}}
    local https_proxy=${https_proxy:-${HTTPS_PROXY:-}}
    local no_proxy=${no_proxy:-${NO_PROXY:-}}
    if [[ -z "$http_proxy" && -z "$https_proxy" ]]; then
        "${dc[@]}" build ui
        return
    fi
    for proxy in "$http_proxy" "$https_proxy"; do
        if [[ ${proxy,,} =~ ^https?://([^/]*@)?(127\.0\.0\.1|localhost|\[::1\])(:[0-9]+)?/?$ ]]; then
            network=(--network host)
            echo 'Building with a loopback proxy on the Docker host.'
            break
        fi
    done
    # Pass only variable names on the command line. Docker's predefined proxy
    # build arguments stay out of the service environment and image history.
    local -x HTTP_PROXY="$http_proxy" HTTPS_PROXY="$https_proxy" NO_PROXY="$no_proxy"
    export http_proxy https_proxy no_proxy
    image=$("${dc[@]}" config --images)
    docker build "${network[@]}" --build-arg http_proxy --build-arg https_proxy --build-arg no_proxy \
        --build-arg HTTP_PROXY --build-arg HTTPS_PROXY --build-arg NO_PROXY -t "$image" .
}

action=${1:-status}
if [[ "$action" == docker || "$action" == init ]]; then
    [[ $# == 1 ]] || { echo "Usage: bash scripts/ops.sh $action" >&2; exit 2; }
    python3 scripts/ops.py init
    if [[ "$action" == init ]]; then exit 0; fi
fi
[[ -f .env && ! -L .env ]] || { echo 'Use a local .env file or run bash scripts/ops.sh docker.' >&2; exit 2; }
case "$action" in
    docker)
        plan=$(python3 scripts/ops.py plan)
        case "$plan" in
            fresh)
                image=$("${dc[@]}" config --images)
                if docker image inspect "$image" >/dev/null 2>&1; then
                    echo "Reusing local image: $image (no source rebuild)"
                    bash scripts/ops.sh install --offline
                else
                    echo "Building image from this checkout: $image"
                    bash scripts/ops.sh install
                fi ;;
            existing) bash scripts/ops.sh up ;;
            *) exit 2 ;;
        esac
        ;;
    credentials|prepare|check|preflight|backup|restore)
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
            build_image
        fi
        python3 scripts/ops.py prepare
        exec bash scripts/ops.sh up ;;
    build)
        python3 scripts/ops.py check
        build_image ;;
    up|start)
        python3 scripts/ops.py check
        python3 scripts/ops.py prestart
        "${dc[@]}" up -d --no-build --pull never --wait --wait-timeout 90 ui
        "${dc[@]}" exec -T ui ./scripts/python - < scripts/health.py
        python3 scripts/ops.py welcome ;;
    restart)
        python3 scripts/ops.py check
        "${dc[@]}" stop ui
        exec bash scripts/ops.sh up ;;
    stop) "${dc[@]}" stop ui ;;
    status)
        "${dc[@]}" ps -a
        "${dc[@]}" exec -T ui ./scripts/python - < scripts/health.py
        python3 scripts/ops.py welcome ;;
    logs) "${dc[@]}" logs --tail 60 ui ;;
    *) echo "Usage: bash scripts/ops.sh docker|credentials|init|preflight|install [--offline]|prepare|check|build|up|start|stop|restart|status|logs|backup|restore ARCHIVE NEW_ROOT" >&2; exit 2 ;;
esac
