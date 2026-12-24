#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
export NEXT_TELEMETRY_DISABLED=1
export WREN_UI_DATA
WREN_UI_DATA=$(mktemp -d /tmp/wren-ui-entry.XXXXXX)
export WREN_WEB_PORT=13118 WREN_API_PORT=8118
export WREN_TEST_DUCKDB="$WREN_UI_DATA/fixture.duckdb"
export WREN_TEST_PGPORT=55439 WREN_TEST_PGHOST
WREN_TEST_PGHOST=$(mktemp -d /tmp/wren-pg-entry.XXXXXX)
export WREN_POSTGRES_SOCKET_DIRS="$WREN_TEST_PGHOST"
pgroot="${WREN_TEST_PGROOT:-/usr}"
pgbin="$pgroot/lib/postgresql/15/bin"
"$pgbin/initdb" -L "$pgroot/share/postgresql/15" -D "$WREN_UI_DATA/pg" -U wren_ui --auth-local=trust --auth-host=scram-sha-256 --no-locale > "$WREN_UI_DATA/pg-init.log" 2>&1
"$pgbin/pg_ctl" -D "$WREN_UI_DATA/pg" -l "$WREN_UI_DATA/pg.log" -o "-p $WREN_TEST_PGPORT -k $WREN_TEST_PGHOST -c listen_addresses=''" -w -t 12 start
cleanup(){
  ./scripts/python scripts/manage.py stop || true
  "$pgbin/pg_ctl" -D "$WREN_UI_DATA/pg" -m fast -w -t 12 stop
}
trap cleanup EXIT
./scripts/python - <<'PY'
import os
import duckdb, psycopg
with duckdb.connect(os.environ["WREN_TEST_DUCKDB"]) as db:
    db.execute("create table ui_duck_orders(id int primary key)")
    db.execute("insert into ui_duck_orders values (1)")
with psycopg.connect(host=os.environ["WREN_TEST_PGHOST"], port=int(os.environ["WREN_TEST_PGPORT"]), dbname="postgres", user="wren_ui") as db:
    db.execute("create table ui_pg_orders(id int primary key)")
    db.execute("insert into ui_pg_orders values (1)")
PY
./scripts/python scripts/manage.py start
node tests/browser-data-connection-entry.cjs
echo BROWSER_EXIT=0
