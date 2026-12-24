"""Read-only metadata adapters. Return the same schema as runtime.discover."""
from contextlib import closing
import json
import subprocess
import sys

from . import sources, foreign_keys
from .storage import Problem, ROOT

# Schema, table, column, native type, comment, primary key position.
COLUMNS = """
SELECT table_schema,table_name,column_name,data_type,NULL AS column_comment,NULL AS pk_position
FROM information_schema.columns
WHERE table_schema NOT IN ('information_schema','pg_catalog','INFORMATION_SCHEMA')
ORDER BY table_schema,table_name,ordinal_position
"""
QUERIES = {
    "doris": """SELECT table_schema,table_name,column_name,data_type,column_comment,
        CASE WHEN column_key='PRI' THEN ordinal_position END
        FROM information_schema.columns WHERE table_schema=DATABASE()
        ORDER BY table_name,ordinal_position""",
    "oracle": """SELECT c.owner,c.table_name,c.column_name,c.data_type,d.comments,k.position
        FROM all_tab_columns c LEFT JOIN all_col_comments d ON d.owner=c.owner
        AND d.table_name=c.table_name AND d.column_name=c.column_name
        LEFT JOIN (SELECT a.owner,a.table_name,a.column_name,a.position FROM all_cons_columns a
        JOIN all_constraints b ON a.owner=b.owner AND a.constraint_name=b.constraint_name
        WHERE b.constraint_type='P') k ON k.owner=c.owner AND k.table_name=c.table_name
        AND k.column_name=c.column_name WHERE c.owner=SYS_CONTEXT('USERENV','CURRENT_SCHEMA')
        ORDER BY c.table_name,c.column_id""",
    "mssql": """SELECT s.name,t.name,c.name,TYPE_NAME(c.user_type_id),CAST(d.value AS nvarchar(4000)),k.key_ordinal
        FROM sys.objects t JOIN sys.schemas s ON s.schema_id=t.schema_id
        JOIN sys.columns c ON c.object_id=t.object_id
        LEFT JOIN sys.extended_properties d ON d.major_id=c.object_id AND d.minor_id=c.column_id
        AND d.class=1 AND d.name='MS_Description'
        LEFT JOIN sys.indexes i ON i.object_id=t.object_id AND i.is_primary_key=1
        LEFT JOIN sys.index_columns k ON k.object_id=t.object_id AND k.index_id=i.index_id AND k.column_id=c.column_id
        WHERE t.type IN ('U','V') AND t.is_ms_shipped=0 ORDER BY s.name,t.name,c.column_id""",
    "clickhouse": """SELECT database,table,name,type,comment,NULL FROM system.columns
        WHERE database=currentDatabase() ORDER BY table,position""",
    "snowflake": """SELECT table_schema,table_name,column_name,data_type,comment,NULL
        FROM information_schema.columns WHERE table_schema=CURRENT_SCHEMA()
        ORDER BY table_name,ordinal_position""",
    "redshift": COLUMNS, "databricks": COLUMNS, "trino": COLUMNS, "athena": COLUMNS,
}
QUERIES["starrocks"] = QUERIES["doris"]


def add_table(tables, catalog, schema, table, description=None):
    return tables.setdefault((catalog,schema,table),dict(catalog=catalog or "",schema=schema or "",
        table=table,description=description,columns=[],primary_keys=[]))


def discover(connector, source, config):
    tables = {}
    keys = []
    unique = []
    db = connector.connection
    if source == "bigquery":
        project = config.get("project_id") or config["billing_project_id"]
        datasets = [config["dataset_id"]] if config.get("dataset_id") else [
            item.dataset_id for item in db.list_datasets(project=project,timeout=10)
            if db.get_dataset(item.reference,timeout=10).location.lower()==config["region"].lower()]
        for dataset in datasets:
            for item in db.list_tables(project+"."+dataset,timeout=10):
                meta = db.get_table(item.reference,timeout=10)
                table = add_table(tables,project,dataset,item.table_id,meta.description)
                table["columns"] = [dict(name=f.name,type=f.field_type,description=f.description) for f in meta.schema]
                pk = getattr(getattr(meta,"table_constraints",None),"primary_key",None)
                if pk:
                    table["primary_keys"] = list(pk.columns)
                for fk in getattr(getattr(meta,"table_constraints",None),"foreign_keys",None) or []:
                    refs = getattr(fk,"column_references",None) or []
                    parent = getattr(fk,"referenced_table",None)
                    if len(refs)==1 and getattr(parent,"project",None)==project:
                        keys.append((dataset,item.table_id,refs[0].referencing_column,
                                     parent.dataset_id,parent.table_id,refs[0].referenced_column))
    elif sources.dialect(source) == "spark":
        schema = config.get("namespace") or db.catalog.currentDatabase()
        catalog = db.catalog.currentCatalog()
        for item in db.catalog.listTables(dbName=schema):
            if item.isTemporary:
                continue
            table = add_table(tables,catalog,schema,item.name,item.description)
            identifier = ".".join("`"+part.replace("`","``")+"`" for part in [catalog,schema,item.name])
            table["columns"] = [dict(name=f.name,type=f.dataType,description=f.description)
                                for f in db.catalog.listColumns(identifier)]
    else:
        scope = {"athena":"schema_name","trino":"schema","databricks":"namespace"}.get(source)
        catalog = config.get("catalog") or config.get("database") or ""
        rows = connector.query(QUERIES[source])
        for schema,name,col,typ,comment,pk in zip(*(column.to_pylist() for column in rows.columns)):
            if scope and config.get(scope) and schema != config[scope]:
                continue
            table = add_table(tables,catalog,schema,name)
            table["columns"].append(dict(name=col,type=typ,description=comment))
            if pk:
                table["primary_keys"].append((int(pk),col))
        for table in tables.values():
            table["primary_keys"] = [col for _,col in sorted(table["primary_keys"])]
        if source == "snowflake":
            keys = foreign_keys.optional(lambda:foreign_keys.snowflake(db))
        elif source in foreign_keys.QUERIES:
            def load_keys(sql):
                result = connector.query(sql)
                return zip(*(column.to_pylist() for column in result.columns))
            keys = foreign_keys.optional(lambda:load_keys(foreign_keys.QUERIES[source]))
            if keys and source in foreign_keys.UNIQUE:
                unique = foreign_keys.optional(lambda:load_keys(foreign_keys.UNIQUE[source]))
    foreign_keys.attach(tables,keys,unique)
    return list(tables.values())


def probe(source, config, list_tables):
    # The SDKs have different socket/retry defaults. Bound the entire probe,
    # including DNS, authentication and all catalog pages, in a child process.
    try:
        result = subprocess.run([str(ROOT/"scripts/python"),"-m","server.catalog"],cwd=ROOT,
            input=json.dumps([source,config,list_tables]),text=True,stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,timeout=95 if sources.dialect(source)=="spark" else 40)
    except subprocess.TimeoutExpired:
        raise Problem("连接或读取元数据超时，请检查服务地址与网络",504,"connection_timeout") from None
    if result.returncode:
        raise Problem("连接失败，请检查驱动、地址、凭据及元数据读取权限",400,"connection_failed")
    return json.loads(result.stdout.splitlines()[-1])


if __name__ == "__main__":
    source, config, listing = json.load(sys.stdin)
    if isinstance(listing,str):
        from .runtime import probe_published_models
        data = {"count":probe_published_models(listing,source,config,isolated=True)}
    elif listing:
        with closing(sources.connector(source,config)) as client:
            data = discover(client,source,config)
    else:
        with closing(sources.connector(source,config)) as client:
            client.query("SELECT 1 FROM DUAL" if source=="oracle" else "SELECT 1")
            data = {"ok":True}
    print(json.dumps(data))
