#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
APP_ROOT=$(pwd)
PG_BIN="$APP_ROOT/.runtime/compat/usr/lib/postgresql/13/bin"
PG_SHARE="$APP_ROOT/.runtime/compat/usr/share/postgresql/13"
mkdir -p work/postgres work/pgsocket
if [ ! -f work/postgres/PG_VERSION ]; then
 "$PG_BIN/initdb" -D "$APP_ROOT/work/postgres" -L "$PG_SHARE" --no-locale -E UTF8 --auth=trust -U wren_test > work/postgres-init.log 2>&1
 cat >> work/postgres/postgresql.conf <<CONFIG
listen_addresses = '127.0.0.1'
port = 55438
unix_socket_directories = '$APP_ROOT/work/pgsocket'
timezone = 'GMT'
log_timezone = 'GMT'
CONFIG
fi
"$PG_BIN/pg_ctl" -D "$APP_ROOT/work/postgres" -l "$APP_ROOT/work/postgres.log" start -w -t 30
