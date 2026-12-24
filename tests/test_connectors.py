"""Offline connector contract tests. No third-party endpoints or credentials."""
import json
import pytest
from server import data_setup, storage, sources, projects, runtime


@pytest.mark.parametrize("name",list(sources.DRIVERS))
def test_source_setup(name,monkeypatch):
    from wren.engine import WrenEngine
    monkeypatch.setattr(WrenEngine,"dry_run",WrenEngine.dry_plan)
    original=runtime.probe_published_models
    monkeypatch.setattr(runtime,"probe_published_models",lambda *args:original(*args,isolated=True))
    storage.init()
    form=sources.form(name)
    assert form["available"],name
    for variant in form["variants"]:
        values={field["name"]:field.get("default") or "demo" for field in variant["fields"] if field["required"]}
        values.update(password="test-private-value",ssl=True,region="us-east-1",region_name="us-east-1",
            credentials=json.dumps(dict(type="service_account",token_uri="https://oauth2.googleapis.com/token")),
            s3_staging_dir="s3://test/",httpPath="/sql/1.0/warehouses/abc")
        if form["selector"]:
            values[form["selector"]]=variant["value"]
        if name in ("doris","starrocks"):
            assert values["port"]==9030
        project=projects.create("Test "+name)
        pid=project["id"]
        table=dict(schema="example",table="inventory",catalog="warehouse",
            columns=[dict(name="id",type="int",description=None)],primary_keys=["id"],description=None)
        monkeypatch.setattr(data_setup,"_discover",lambda source,conn:[table])
        data_setup.finish_database(pid,dict(source=name,connection=values,base_revision=project["draft_revision"],
            display_name=name,tables=[data_setup._table_key(table)]),"admin")
        published=storage.get("project",pid)
        assert published["data_source"]==name
        root=projects.path_for(pid,published["active_release_id"])
        cfg=storage.secret("conn:"+pid)
        fields=sources.public(cfg)
        assert not fields.keys() & sources.PRIVATE
        assert projects.database_parameters(name,fields,cfg)==cfg
        assert "test-private-value" not in (storage.DATA/"profiles"/pid/"profiles.yml").read_text()
        assert "test-private-value" not in (storage.DATA/"secrets.json").read_text()
        result=runtime.query(root,name,cfg,"SELECT * FROM inventory",mode="plan")
        assert "inventory" in result["planned_sql"].lower()


@pytest.mark.parametrize("driver,option,encoded", [
    ("FreeTDS", "require", "require"),
    ("FreeTDS", "request", "request"),
    ("FreeTDS", "require;UID=bad", "{require;UID=bad}"),
    ("ODBC Driver 18 for SQL Server", "require", "{require}"),
])
def test_mssql_encryption_encoding(monkeypatch, driver, option, encoded):
    from unittest.mock import Mock
    from wren.connector import mssql

    odbc = Mock()
    monkeypatch.setattr(mssql, "pyodbc", odbc)
    mssql._connect_mssql_pyodbc(
        "sql-host", "1433", "sample", "reader", "a};b", driver,
        {"Encryption": option},
    )
    connection_string = odbc.connect.call_args.args[0]
    assert connection_string.endswith(";Encryption=" + encoded)
    assert ";PWD={a}};b};" in connection_string
