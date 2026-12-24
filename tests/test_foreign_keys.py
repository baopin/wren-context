import duckdb
import pytest

from server import data_setup, foreign_keys, runtime, storage


def test_discover_only_explicit_single_column_keys(tmp_path):
    with duckdb.connect(str(tmp_path/"test.duckdb")) as db:
        db.execute("CREATE TABLE parent(id INTEGER PRIMARY KEY)")
        db.execute("CREATE TABLE child(parent_id INTEGER REFERENCES parent(id))")
        db.execute("CREATE TABLE same_name(parent_id INTEGER)")
        db.execute("CREATE TABLE detail(id INTEGER PRIMARY KEY REFERENCES parent(id))")
        db.execute("CREATE TABLE compound(a INTEGER,b INTEGER,PRIMARY KEY(a,b))")
        db.execute("CREATE TABLE other(x INTEGER,y INTEGER,FOREIGN KEY(x,y) REFERENCES compound(a,b))")
    tables = runtime.discover("duckdb",{"url":str(tmp_path)})
    mapping = {data_setup._table_key(t):t for t in tables}
    models = {t["table"]:t for t in tables}
    found = data_setup._database_relations({},list(mapping),mapping,models)
    assert {tuple(row["models"]):row["join_type"] for row in found} == {
        ("child","parent"):"MANY_TO_ONE",("detail","parent"):"ONE_TO_ONE"}
    assert data_setup._database_relations({},["test.main.child"],mapping,models)==[]
    assert data_setup._database_relations({"relationships":[]},list(mapping),mapping,models)==[]
    manual = dict(from_model="parent",to_model="child",from_column="id",to_column="parent_id",join_type="ONE_TO_MANY")
    override = data_setup._database_relations({"relationships":[manual]},list(mapping),mapping,models)
    assert len(override)==1 and override[0]["join_type"]=="ONE_TO_MANY"
    with pytest.raises(storage.Problem):
        data_setup._database_relations({"relationships":[dict(manual,from_key="missing")]},list(mapping),mapping,models)


def test_optional_keys():
    def denied():
        raise PermissionError()
    assert foreign_keys.optional(denied)==[]
    tables = {name:dict(catalog="demo",schema="visible",table=name,primary_keys=[],
                        columns=[dict(name="id",type="integer")]) for name in ("a","b")}
    foreign_keys.attach(tables,[("other","a","id","visible","b","id"),
                                ("visible","a","id","visible","b","hidden")])
    assert "foreign_keys" not in tables["a"]


def test_incremental_import_respects_physical_keys_and_selected_columns(tmp_path):
    from server import projects

    with duckdb.connect(str(tmp_path/"db.duckdb")) as db:
        db.execute("CREATE TABLE account(id INTEGER PRIMARY KEY)")
        db.execute("CREATE TABLE shipment(id INTEGER PRIMARY KEY, buyer INTEGER REFERENCES account(id), recipient INTEGER REFERENCES account(id))")
        db.execute("CREATE TABLE unrelated(buyer INTEGER)")
    tables = runtime.discover("duckdb", {"url":str(tmp_path)})
    models = {t["table"]: projects.source_table_definition("duckdb", t) for t in tables}
    def edges(*added, existing=None):
        return foreign_keys.imported_relationships(tables, models, set(added), existing or [])
    assert not edges("unrelated")
    incoming = edges("account")
    assert len(incoming) == 2
    assert edges("shipment") == incoming
    assert len({row["name"] for row in incoming}) == 2
    assert all(row["models"] == ["shipment","account"] for row in incoming)
    assert not edges("account",existing=incoming)
    # Only a selected, physical source column may be an endpoint.
    models["shipment"]["columns"] = [c for c in models["shipment"]["columns"] if c["name"] != "buyer"]
    models["shipment"]["columns"].append(dict(name="buyer",type="integer",is_calculated=True))
    assert [r["condition"] for r in edges("account")] == ['"shipment"."recipient" = "account"."id"']
    models["account"]["table_reference"]["schema"] = "other"
    assert not edges("account")
    models["account"]["table_reference"].update(schema="main",catalog="different")
    assert not edges("shipment")
