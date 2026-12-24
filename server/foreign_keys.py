"""Read explicit single-column constraints. Never infer joins from column names."""
import logging
from collections import defaultdict
from contextlib import closing

POSTGRES = """
SELECT ns.nspname,t.relname,a.attname,rs.nspname,r.relname,b.attname
FROM pg_catalog.pg_constraint f
JOIN pg_catalog.pg_class t ON t.oid=f.conrelid
JOIN pg_catalog.pg_namespace ns ON ns.oid=t.relnamespace
JOIN pg_catalog.pg_class r ON r.oid=f.confrelid
JOIN pg_catalog.pg_namespace rs ON rs.oid=r.relnamespace
JOIN pg_catalog.pg_attribute a ON a.attrelid=t.oid AND a.attnum=f.conkey[1]
JOIN pg_catalog.pg_attribute b ON b.attrelid=r.oid AND b.attnum=f.confkey[1]
WHERE f.contype='f' AND array_length(f.conkey,1)=1 AND array_length(f.confkey,1)=1
"""
MYSQL = """
SELECT table_schema,table_name,MIN(column_name),referenced_table_schema,referenced_table_name,
       MIN(referenced_column_name)
FROM information_schema.key_column_usage
WHERE table_schema=DATABASE() AND referenced_table_schema=DATABASE()
GROUP BY table_schema,table_name,constraint_name,referenced_table_schema,referenced_table_name
HAVING COUNT(*)=1 AND MAX(ordinal_position)=1
"""
DUCKDB = """
SELECT schema_name,table_name,constraint_column_names[1],schema_name,referenced_table,referenced_column_names[1]
FROM duckdb_constraints()
WHERE database_name=current_database() AND constraint_type='FOREIGN KEY'
AND len(constraint_column_names)=1 AND len(referenced_column_names)=1
"""
QUERIES = {
    "doris": MYSQL, "starrocks": MYSQL, "redshift": POSTGRES,
    "mssql": """
        SELECT OBJECT_SCHEMA_NAME(parent_object_id),OBJECT_NAME(parent_object_id),
               COL_NAME(parent_object_id,MIN(parent_column_id)),
               OBJECT_SCHEMA_NAME(referenced_object_id),OBJECT_NAME(referenced_object_id),
               COL_NAME(referenced_object_id,MIN(referenced_column_id))
        FROM sys.foreign_key_columns
        GROUP BY constraint_object_id,parent_object_id,referenced_object_id HAVING COUNT(*)=1""",
    "oracle": """
        SELECT a.owner,a.table_name,MIN(a.column_name),b.owner,b.table_name,MIN(b.column_name)
        FROM all_constraints f
        JOIN all_cons_columns a ON a.owner=f.owner AND a.constraint_name=f.constraint_name
        JOIN all_cons_columns b ON b.owner=f.r_owner AND b.constraint_name=f.r_constraint_name
          AND b.position=a.position
        WHERE f.constraint_type='R' AND f.owner=SYS_CONTEXT('USERENV','CURRENT_SCHEMA')
        GROUP BY a.owner,a.table_name,f.constraint_name,b.owner,b.table_name HAVING COUNT(*)=1""",
    "databricks": """
        SELECT a.table_schema,a.table_name,MIN(a.column_name),b.table_schema,b.table_name,MIN(b.column_name)
        FROM information_schema.referential_constraints f
        JOIN information_schema.key_column_usage a ON a.constraint_catalog=f.constraint_catalog
          AND a.constraint_schema=f.constraint_schema AND a.constraint_name=f.constraint_name
        JOIN information_schema.key_column_usage b ON b.constraint_catalog=f.unique_constraint_catalog
          AND b.constraint_schema=f.unique_constraint_schema AND b.constraint_name=f.unique_constraint_name
        WHERE a.table_catalog=current_catalog() AND b.table_catalog=current_catalog()
        GROUP BY a.table_schema,a.table_name,f.constraint_name,b.table_schema,b.table_name HAVING COUNT(*)=1""",
}

# Only a whole-table, single-key unique index proves the child side is unique.
# Read this independently so a denied statistics view cannot hide a foreign key.
UNIQUE = {
    "postgres": """
        SELECT s.nspname,t.relname,c.attname FROM pg_catalog.pg_index i
        JOIN pg_catalog.pg_class t ON t.oid=i.indrelid
        JOIN pg_catalog.pg_namespace s ON s.oid=t.relnamespace
        JOIN pg_catalog.pg_attribute c ON c.attrelid=t.oid AND c.attnum=i.indkey[0]
        WHERE i.indisunique AND i.indisvalid AND i.indpred IS NULL AND i.indnkeyatts=1""",
    "mysql": """
        SELECT table_schema,table_name,MIN(column_name) FROM information_schema.statistics
        WHERE table_schema=DATABASE() AND non_unique=0
        GROUP BY table_schema,table_name,index_name HAVING COUNT(*)=1 AND MAX(seq_in_index)=1""",
    "duckdb": """
        SELECT schema_name,table_name,constraint_column_names[1] FROM duckdb_constraints()
        WHERE database_name=current_database() AND constraint_type='UNIQUE'
        AND len(constraint_column_names)=1""",
    "mssql": """
        SELECT OBJECT_SCHEMA_NAME(i.object_id),OBJECT_NAME(i.object_id),
               COL_NAME(i.object_id,MIN(c.column_id))
        FROM sys.indexes i JOIN sys.index_columns c ON i.object_id=c.object_id AND i.index_id=c.index_id
        WHERE i.is_unique=1 AND i.is_disabled=0 AND i.has_filter=0 AND c.key_ordinal>0
        GROUP BY i.object_id,i.index_id HAVING COUNT(*)=1""",
    "oracle": """
        SELECT a.owner,a.table_name,MIN(a.column_name)
        FROM all_constraints f JOIN all_cons_columns a ON a.owner=f.owner AND a.constraint_name=f.constraint_name
        WHERE f.constraint_type='U' AND f.status='ENABLED' AND f.owner=SYS_CONTEXT('USERENV','CURRENT_SCHEMA')
        GROUP BY a.owner,a.table_name,f.constraint_name HAVING COUNT(*)=1""",
}


def snowflake(db):
    with closing(db.cursor()) as cursor:
        cursor.execute("SHOW IMPORTED KEYS IN SCHEMA")
        names = [col[0].lower() for col in cursor.description]
        groups = defaultdict(list)
        for values in cursor.fetchall():
            row = dict(zip(names, values))
            if row["fk_database_name"] == row["pk_database_name"] and row["fk_name"]:
                groups[row["fk_schema_name"],row["fk_table_name"],row["fk_name"]].append(row)
        for rows in groups.values():
            if len(rows)==1 and int(rows[0]["key_sequence"])==1:
                row = rows[0]
                yield tuple(row[side+"_"+key+"_name"] for side in ("fk","pk")
                            for key in ("schema","table","column"))


def optional(fetch):
    # A role with SELECT on a table may lack access to its constraint catalog.
    try:
        return list(fetch())
    except Exception as exc:
        logging.getLogger(__name__).info("Foreign key metadata unavailable: %s", type(exc).__name__)
        return []


def attach(tables, rows, unique=()):
    """Resolve both endpoints against visible columns in the same catalog."""
    if not rows:
        return
    from . import modeling
    from .storage import Problem
    by_name = {(t["schema"],t["table"]):t for t in tables.values()}
    unique = set(unique)
    for schema,name,column,parent_schema,parent_name,parent_column in rows:
        child = by_name.get((schema,name))
        parent = by_name.get((parent_schema,parent_name))
        if not child or not parent or child["catalog"] != parent["catalog"] or name == parent_name:
            continue
        one = child["primary_keys"] == [column] or (schema,name,column) in unique
        draft = dict(from_model=name,from_column=column,to_model=parent_name,to_column=parent_column,
                     join_type="ONE_TO_ONE" if one else "MANY_TO_ONE",
                     from_key=".".join((child["catalog"],schema,name)),
                     to_key=".".join((parent["catalog"],parent_schema,parent_name)))
        try:
            modeling._relation(draft,{name:child,parent_name:parent},[])
        except Problem:
            continue
        found = child.setdefault("foreign_keys",[])
        if draft not in found:
            found.append(draft)


def imported_relationships(available, models, added, existing):
    """Find FKs touching a newly imported model, including incoming references."""
    from . import modeling

    # Resolve the physical table before using its model name. Skip ambiguous
    # aliases, unselected columns and views backed by custom SQL.
    by_table = defaultdict(list)
    for table in available:
        by_table[table["schema"], table["table"]].append(table)
    mapped = defaultdict(list)
    for name, model in models.items():
        ref = model.get("table_reference")
        if not ref or model.get("ref_sql"):
            continue
        matches = [t for t in by_table[ref.get("schema"), ref.get("table")]
                   if not ref.get("catalog") or ref["catalog"] == t["catalog"]]
        if len(matches) == 1:
            t = matches[0]
            mapped[".".join((t["catalog"], t["schema"], t["table"]))].append(name)

    result = []
    for table in available:
        for fk in table.get("foreign_keys", []):
            child, parent = mapped[fk["from_key"]], mapped[fk["to_key"]]
            if len(child) != 1 or len(parent) != 1:
                continue
            left, right = child[0], parent[0]
            if left not in added and right not in added:
                continue
            draft = dict(fk, from_model=left, to_model=right)
            ends = [(left, fk["from_column"]), (right, fk["to_column"])]
            if not all(any(c["name"] == col and not c.get("is_calculated") and not c.get("relationship")
                           for c in models[name].get("columns", [])) for name, col in ends):
                continue
            signature = frozenset(ends)
            if any(modeling._signature(r) == signature for r in existing + result):
                continue
            result.append(modeling._relation(draft, models, existing + result))
    return result
