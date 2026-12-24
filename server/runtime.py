import base64,json,decimal,datetime,math,hashlib,os
from contextlib import closing
from importlib.util import find_spec
from pathlib import Path
from dataclasses import replace
from .storage import Problem,DATA

def check_postgres_target(host):
    if isinstance(host,str) and host.startswith("/"):
        socket_dirs={str(Path(entry).resolve()) for entry in os.environ.get("WREN_POSTGRES_SOCKET_DIRS","").split(",") if entry}
        if str(Path(host).resolve()) in socket_dirs:return host
        raise Problem("PostgreSQL 本地套接字目录未在部署中授权",403,"connection_host")
    if not isinstance(host,str) or not host or any(c in host for c in ("/",","," ","\t","\n")):
        raise Problem("PostgreSQL 地址必须为单个主机名或 IP",400,"connection_host")
    canonical=host.rstrip(".").lower()
    policy={entry.strip().rstrip(".").lower() for entry in os.environ.get("WREN_POSTGRES_HOSTS","").split(",") if entry.strip()}
    if policy and canonical not in policy:
        raise Problem("PostgreSQL 地址不在部署许可名单中",403,"connection_host")
    return host

def mysql_available():
    return find_spec("MySQLdb") is not None

def check_mysql_target(host):
    if not isinstance(host,str) or not host or any(c in host for c in ("/",","," ","\t","\n","\\","@")):
        raise Problem("MySQL 地址必须为单个主机名或 IP",400,"connection_host")
    policy={entry.strip().rstrip(".").lower() for entry in os.environ.get("WREN_MYSQL_HOSTS","").split(",") if entry.strip()}
    if policy and host.rstrip(".").lower() not in policy:
        raise Problem("MySQL 地址不在部署许可名单中",403,"connection_host")
    return host

def _mysql_options():
    return {"connect_timeout":5,"read_timeout":30,"write_timeout":15,"local_infile":0,
            "init_command":"SET SESSION TRANSACTION READ ONLY"}

def _mysql_connection(connection):
    import MySQLdb
    ssl={"ssl":{},"ssl_mode":"REQUIRED"} if connection.get("ssl") else {"ssl_mode":"DISABLED"}
    host=check_mysql_target(connection.get("host"))
    return MySQLdb.connect(host="127.0.0.1" if host=="localhost" else host,port=connection["port"],
                           user=connection["user"],passwd=connection.get("password",""),db=connection["database"],
                           charset="utf8mb4",**ssl,**_mysql_options())

def normalize(v):
    if isinstance(v,(datetime.date,datetime.datetime,datetime.time)):return v.isoformat()
    if isinstance(v,decimal.Decimal):return str(v)
    if isinstance(v,int) and abs(v)>9007199254740991:return str(v)
    if isinstance(v,float) and not math.isfinite(v):return None
    if isinstance(v,bytes):return base64.b64encode(v).decode()
    if isinstance(v,(list,tuple)):return [normalize(x) for x in v]
    if isinstance(v,dict):return {str(k):normalize(x) for k,x in v.items()}
    return v

def engine(root,source,connection):
    from wren.engine import WrenEngine
    path=Path(root)/"target/mdl.json"
    if not path.exists():raise Problem("请先校验并发布项目",409,"not_published")
    manifest=json.loads(path.read_text())
    if source=="postgres" and connection:check_postgres_target(connection.get("host"))
    if source=="postgres" and connection:connection={**connection,"kwargs":{**connection.get("kwargs",{}),"client_encoding":"UTF8","sslmode":"require" if connection.get("ssl") else "prefer","connect_timeout":"5","options":f"-c statement_timeout={int(os.environ.get('WREN_STATEMENT_SECONDS',30))*1000} -c default_transaction_read_only=on"}}
    if source=="mysql" and connection:
        from wren.model import MySqlConnectionInfo

        check_mysql_target(connection.get("host"))
        use_ssl=connection.get("ssl")
        info=MySqlConnectionInfo(
            host=connection["host"],port=str(connection["port"]),database=connection["database"],
            user=connection["user"],password=connection.get("password"),sslMode="required" if use_ssl else "disabled",
        )
        # Wren validates connection parameters here; MySQLdb requires numeric driver options.
        info.kwargs={**_mysql_options(),**({} if use_ssl else {"ssl_mode":"DISABLED"})}
        connection=info
    from . import sources
    engine_type = WrenEngine
    if sources.dialect(source) == "spark":
        class SessionEngine(WrenEngine):
            def _get_connector(self):
                if self._connector is None:
                    self._connector = sources.connector(source, connection)
                return self._connector
        engine_type = SessionEngine
    info = connection
    if source not in ("mysql","postgres","duckdb") and connection:
        info = sources.connection_info(source, connection)
    return engine_type(base64.b64encode(json.dumps(manifest).encode()).decode(),sources.dialect(source),info,fallback=False),manifest

def check_sql(sql,source,manifest):
    from sqlglot import parse,exp
    from wren.config import WrenConfig
    from wren.policy import validate_sql_policy
    from wren.read_only import validate_read_only_query
    from wren.mdl.cte_rewriter import get_sqlglot_dialect
    from wren.model.data_source import DataSource
    from . import sources
    dialect=get_sqlglot_dialect(DataSource(sources.dialect(source)))
    if not isinstance(sql,str) or len(sql)>50000:raise Problem("SQL 超过允许长度")
    statements=[item for item in parse(sql,dialect=dialect) if item is not None and not (isinstance(item,exp.Semicolon) and not item.args)]
    if len(statements)!=1 or statements[0] is None:raise Problem("只允许一条查询")
    s=statements[0]
    canonical=s.sql(dialect=dialect,comments=False)
    validate_read_only_query(canonical,dialect)
    if any(t.db or t.catalog for t in s.find_all(exp.Table)):raise Problem("只能查询未限定 schema 的语义模型")
    if any(w.args.get("recursive") for w in s.find_all(exp.With)):raise Problem("不支持递归查询")
    names={m["name"] for key in ("models","views") for m in manifest.get(key,[])}
    validate_sql_policy(s,names,replace(WrenConfig(),strict_mode=True,allowed_source_functions=frozenset()))
    return canonical

def query(root,source,connection,sql,mode="query",limit=1000,*,cancel_on_terminate=False):
    eng,manifest=engine(root,source,connection)
    try:
        if cancel_on_terminate and source == "postgres" and mode != "plan":
            return postgres_worker_query(eng,manifest,source,sql,mode,limit)
        return _query(eng,manifest,source,sql,mode,limit)
    finally:
        eng.close()

def postgres_worker_query(eng, manifest, source, sql, mode, limit):
    import signal
    import threading
    import psycopg

    stop = threading.Event()
    finished = threading.Event()
    previous = signal.signal(signal.SIGTERM, lambda *_: stop.set())
    canceller = None
    try:
        connection = eng._get_connector().connection

        def cancel_pending_statement():
            while not finished.wait(0.05):
                if stop.is_set():
                    try:
                        # Psycopg cancels the original backend through its separate cancel channel.
                        connection.cancel_safe(timeout=0.5)
                    except (psycopg.Error, TimeoutError):
                        return

        if stop.is_set():
            raise SystemExit(143)
        canceller = threading.Thread(target=cancel_pending_statement, daemon=True)
        canceller.start()
        try:
            return _query(eng,manifest,source,sql,mode,limit)
        except Exception as exc:
            cause = exc
            while cause is not None:
                if stop.is_set() and isinstance(cause, psycopg.errors.QueryCanceled):
                    print("postgres_cancel_acknowledged", flush=True)
                    break
                cause = cause.__cause__
            raise
    finally:
        finished.set()
        if canceller is not None:
            canceller.join(timeout=0.7)
        signal.signal(signal.SIGTERM, previous)
        if stop.is_set():
            raise SystemExit(143)

def _query(eng,manifest,source,sql,mode,limit):
    submitted_sql=sql
    sql=check_sql(sql,source,manifest)
    planned=eng.dry_plan(sql)
    if mode=="plan":return {"sql":sql,"planned_sql":planned,"valid":True}
    if mode=="validate":
        eng.dry_run(sql);return {"sql":sql,"planned_sql":planned,"valid":True}
    limit=max(1,min(int(limit),1000))
    table=eng.query(sql,limit=limit+1,read_only=True)
    truncated=table.num_rows>limit;table=table.slice(0,limit)
    columns=[{"id":"c"+str(i),"name":field.name,"type":str(field.type),"display_name":field.name} for i,field in enumerate(table.schema)]
    arrays=[col.to_pylist() for col in table.columns]
    rows=[[normalize(arrays[j][i]) for j in range(len(arrays))] for i in range(table.num_rows)]
    result={"sql":sql,"submitted_sql":submitted_sql,"planned_sql":planned,"columns":columns,"rows":rows,"truncated":truncated,"row_limit":limit,"row_count":len(rows)}
    if len(json.dumps(result,ensure_ascii=False).encode())>5*1024*1024:raise Problem("结果超过 5 MiB，请缩小查询范围",413,"result_too_large")
    return result

def suggest_chart(columns, rows):
    if len(rows) < 2:
        return None
    numeric = []
    dimensions = []
    for index, column in enumerate(columns):
        values = [row[index] for row in rows if row[index] is not None]
        if len(values) < 2:
            continue
        field_type = column["type"].lower()
        if field_type.startswith(("int", "uint", "float", "double", "decimal")):
            numbers = [decimal.Decimal(str(value)) for value in values]
            if all(number.is_finite() and abs(number) <= 9007199254740991 for number in numbers):
                numeric.append((index, column["id"]))
        elif field_type.startswith(("date", "timestamp", "string", "large_string", "bool")):
            if field_type.startswith(("date", "timestamp")) and len(set(values)) == len(values):
                dimensions.insert(0, ("line", index, column["id"]))
            elif len(set(values)) > 1 and len(set(values)) <= 30:
                dimensions.append(("bar", index, column["id"]))
    if not numeric:
        return None
    for kind, index, x in dimensions:
        for metric, y in numeric:
            if sum(row[index] is not None and row[metric] is not None for row in rows) >= 2:
                return {"kind": kind, "x": x, "y": y}
    if len(numeric) >= 2:
        (first, x), (second, y) = numeric[:2]
        if sum(row[first] is not None and row[second] is not None for row in rows) >= 2:
            return {"kind": "point", "x": x, "y": y}
    return None

def probe_published_models(root, source, connection, *, isolated=False):
    if not isolated and source not in ("duckdb","postgres","mysql"):
        from .catalog import probe
        return probe(source,connection,str(root))["count"]
    eng, manifest = engine(root, source, connection)
    try:
        models = manifest.get("models", []) + manifest.get("views", [])
        for model in models:
            name = model["name"].replace('"', '""')
            sql = check_sql(f'SELECT * FROM "{name}"',source,manifest)
            eng.dry_run(sql)
        return len(models)
    except Exception as exc:
        raise Problem("连接成功，但已发布模型所需的数据表或字段不可访问", 400,
                      "published_models_unavailable") from exc
    finally:
        eng.close()

def connection_test(source,conn):
    if source not in ("mysql","postgres","duckdb"):
        from .catalog import probe
        return probe(source,conn,False)
    if source=="mysql":
        with closing(_mysql_connection(conn)) as connection, closing(connection.cursor()) as cursor:
            cursor.execute("SELECT 1")
            return {"ok":cursor.fetchone()[0]==1}
    if source=="postgres":
        import psycopg
        with psycopg.connect(host=check_postgres_target(conn.get("host")),port=int(conn["port"]),dbname=conn["database"],user=conn["user"],password=conn.get("password",""),sslmode="require" if conn.get("ssl") else "prefer",client_encoding="UTF8",connect_timeout=5,options="-c statement_timeout=30000 -c default_transaction_read_only=on") as c:
            return {"ok":c.execute("SELECT 1").fetchone()[0]==1}
    import duckdb
    files=list(Path(conn["url"]).glob("*.duckdb"))
    if not files:raise Problem("项目尚无 DuckDB 数据文件")
    with duckdb.connect(str(files[0]),read_only=True) as c:return {"ok":c.execute("SELECT 1").fetchone()[0]==1}

def discover(source,conn):
    from . import foreign_keys as fk
    if source not in ("mysql","postgres","duckdb"):
        from .catalog import probe
        return probe(source,conn,True)
    if source=="mysql":
        with closing(_mysql_connection(conn)) as connection, closing(connection.cursor()) as cursor:
            cursor.execute("""
                SELECT c.table_schema,c.table_schema,c.table_name,c.column_name,
                    CASE WHEN c.data_type IN ('decimal','numeric') THEN c.column_type ELSE c.data_type END,
                    NULLIF(c.column_comment,''),NULLIF(t.table_comment,''),k.ordinal_position
                FROM information_schema.columns c JOIN information_schema.tables t
                  ON t.table_schema=c.table_schema AND t.table_name=c.table_name
                LEFT JOIN information_schema.key_column_usage k
                  ON k.table_schema=c.table_schema AND k.table_name=c.table_name
                  AND k.column_name=c.column_name AND k.constraint_name='PRIMARY'
                WHERE c.table_schema=%s AND t.table_type IN ('BASE TABLE','VIEW')
                ORDER BY c.table_name,c.ordinal_position
            """,(conn["database"],))
            rows=cursor.fetchall()
            def mysql_keys(sql):
                cursor.execute(sql)
                return cursor.fetchall()
            keys=fk.optional(lambda:mysql_keys(fk.MYSQL))
            unique=fk.optional(lambda:mysql_keys(fk.UNIQUE[source])) if keys else []
    elif source=="postgres":
        import psycopg
        with psycopg.connect(host=check_postgres_target(conn.get("host")),port=int(conn["port"]),dbname=conn["database"],
            user=conn["user"],password=conn.get("password",""),sslmode="require" if conn.get("ssl") else "prefer",
            client_encoding="UTF8",connect_timeout=5,options="-c statement_timeout=30000 -c default_transaction_read_only=on") as c:
            rows=c.execute("""
                SELECT cols.table_catalog,cols.table_schema,cols.table_name,cols.column_name,cols.data_type,
                    col_description(rel.oid,att.attnum),obj_description(rel.oid,'pg_class'),
                    array_position(ind.indkey::smallint[],att.attnum)
                FROM information_schema.columns cols
                JOIN pg_namespace ns ON ns.nspname=cols.table_schema
                JOIN pg_class rel ON rel.relnamespace=ns.oid AND rel.relname=cols.table_name
                JOIN pg_attribute att ON att.attrelid=rel.oid AND att.attname=cols.column_name
                LEFT JOIN pg_index ind ON ind.indrelid=rel.oid AND ind.indisprimary
                WHERE cols.table_schema NOT IN ('pg_catalog','information_schema')
                ORDER BY cols.table_schema,cols.table_name,cols.ordinal_position
            """).fetchall()
            keys=fk.optional(lambda:c.execute(fk.POSTGRES).fetchall())
            unique=fk.optional(lambda:c.execute(fk.UNIQUE[source]).fetchall()) if keys else []
    else:
        import duckdb
        databases=sorted(Path(conn["url"]).glob("*.duckdb"))
        if not databases:raise Problem("项目尚无 DuckDB 数据文件")
        with duckdb.connect(str(databases[0]),read_only=True) as c:
            rows=c.execute("""
                SELECT col.database_name,col.schema_name,col.table_name,col.column_name,col.data_type,
                    col.comment,tbl.comment,list_position(pk.constraint_column_names,col.column_name)
                FROM duckdb_columns() col
                LEFT JOIN duckdb_tables() tbl ON tbl.table_oid=col.table_oid AND tbl.database_name=col.database_name
                LEFT JOIN duckdb_constraints() pk ON pk.table_oid=col.table_oid AND pk.database_name=col.database_name
                    AND pk.constraint_type='PRIMARY KEY'
                WHERE NOT col.internal AND col.database_name=current_database()
                ORDER BY col.schema_name,col.table_name,col.column_index
            """).fetchall()
            keys=fk.optional(lambda:c.execute(fk.DUCKDB).fetchall())
            unique=fk.optional(lambda:c.execute(fk.UNIQUE[source]).fetchall()) if keys else []
    tables={}
    for catalog,schema,table,col,typ,comment,table_comment,pk_position in rows:
        key=(catalog,schema,table)
        entry=tables.setdefault(key,{"catalog":catalog,"schema":schema,"table":table,
            "description":table_comment,"columns":[],"primary_keys":[]})
        entry["columns"].append({"name":col,"type":typ,"description":comment})
        if pk_position is not None:entry["primary_keys"].append((pk_position,col))
    for entry in tables.values():
        entry["primary_keys"]=[name for _,name in sorted(entry["primary_keys"])]
    fk.attach(tables, keys, unique)
    return list(tables.values())
