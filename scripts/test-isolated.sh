#!/usr/bin/env bash
# Run only explicitly supplied images. Test database has no route to the host.
set -euo pipefail
cd "$(dirname "$0")/.."
: "${WREN_TEST_IMAGE:?Set WREN_TEST_IMAGE to the locally built candidate}"
pg_image=${WREN_TEST_PG_IMAGE:-postgres:16}
docker image inspect "$WREN_TEST_IMAGE" "$pg_image" >/dev/null
mounts=()
if [[ -n "${WREN_TEST_SAMPLES:-}" ]]; then
    [[ -d "$WREN_TEST_SAMPLES" && "$WREN_TEST_SAMPLES" == /* ]] || exit 2
    mounts+=(--mount "type=bind,source=$WREN_TEST_SAMPLES,target=/app/sample-data,readonly")
fi
pg=$(docker run --pull never --rm -d --network none --tmpfs /var/lib/postgresql/data \
  -e POSTGRES_USER=wren_test -e POSTGRES_DB=postgres -e POSTGRES_HOST_AUTH_METHOD=trust \
  "$pg_image" -p 55438 -c listen_addresses=127.0.0.1)
trap 'docker stop -t 10 "$pg" >/dev/null' EXIT
timeout 35 docker exec "$pg" sh -ec 'until pg_isready -h 127.0.0.1 -p 55438 -U wren_test -d postgres >/dev/null; do sleep 1; done'
suite() {
    docker run --pull never --rm --network "container:$pg" --cpus=2 --memory=3500m \
      -e WREN_TEST_DISPOSABLE_POSTGRES=1 -e WREN_UI_DATA=/tmp/wren-test \
      -e REQUIRE_SAMPLE_PACKS=1 "${mounts[@]}" "$WREN_TEST_IMAGE" \
      ./scripts/python -m pytest -q -p no:cacheprovider --tb=short "$@"
}
suite tests/test_workspace_creation.py
suite tests --ignore=tests/test_workspace_creation.py
