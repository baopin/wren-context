"""Exercise setup through the project's actual API and query its published models."""
import os
import pytest
from fastapi.testclient import TestClient

from server import projects, runtime, storage
from server.app import app
from server import data_setup


CASES = {
    "hotel-reviews": (3, 2, "SELECT count(*) FROM reviews r JOIN hotels h ON r.hotel_id=h.hotel_id JOIN users u ON u.user_id=r.user_id", 50000),
    "supply-chain": (6, 5, "SELECT count(*) FROM sales s JOIN products p ON p.sku=s.sku JOIN suppliers v ON v.supplier_id=s.supplier_id JOIN customers c ON c.customer_id=s.customer_id JOIN shipping sh ON sh.sku=s.sku JOIN manufacturing m ON m.sku=s.sku", 100),
    "credit-card": (5, 5, "SELECT count(*) FROM transactions t JOIN cards c ON c.id=t.card_id JOIN users u ON u.id=t.client_id", 13305915),
    "human-resources": (6, 6, "SELECT count(*) FROM employees e JOIN salaries s ON s.emp_no=e.emp_no", 2844047),
    "ecommerce": (9, 9, "SELECT count(*) FROM orders o JOIN customers c ON c.customer_id=o.customer_id", 99441),
}


def test_no_pack(tmp_path, monkeypatch):
    monkeypatch.setenv("WREN_UI_SAMPLE_DIRECTORY",str(tmp_path))
    assert set(data_setup.capabilities()["samples"])==set(CASES)
    assert not any(data_setup.capabilities()["samples"].values())
    for name in [None, [], "../", "hotel-reviews"]:
        with pytest.raises(storage.Problem) as error:
            data_setup.finish_sample("invalid",{"dataset":name},"invalid")
        assert error.value.code=="sample_unavailable"


@pytest.mark.parametrize("key",CASES)
@pytest.mark.parametrize("as_default",[False, True])
def test_sample(key,as_default):
    if not data_setup.sample_available(key) and not os.getenv("REQUIRE_SAMPLE_PACKS"):
        pytest.skip("No installed sample data")
    count, edges, sql, rows = CASES[key]
    with TestClient(app) as client:
        auth=client.post("/api/auth/login",json={"name":"admin","password":os.environ["WREN_UI_ADMIN_PASSWORD"]}).json()
        client.headers["X-CSRF-Token"]=auth["csrf"]
        if as_default:
            org=client.post("/api/organizations",json={"name":"Default "+key}).json()
            project=org["default_project"]
        else:
            project=client.post("/api/projects/",json={"name":"test-"+key,"data_source":"postgres"}).json()
        pid=project["id"]
        base="/api/projects/"+pid
        assert client.get(base+"/setup").json()["samples"][key]
        body={"dataset":key,"base_revision":project["draft_revision"]}
        res=client.post(base+"/setup/sample",json=body)
        assert res.status_code==200,res.text
        assert len(res.json()["models"])==count
        details=client.get(base).json()
        if as_default:
            assert details["name"]=="Default Project" and details["is_default"] and details["project_type"]=="agent"
            assert projects.ensure_default_project(org)["id"]==pid
        assert details["sample_dataset"]==key and details["setup_source"]=="sample"
        assert len(details["models"])==count and len(details["relationships"])==edges
        root=projects.path_for(pid,details["active_release_id"])
        conn=storage.secret("conn:"+pid)
        data=runtime.query(root,"duckdb",conn,sql)
        assert data["rows"]==[[rows]]
        print(key,count,edges,data["rows"],flush=True)
        if key == "ecommerce":
            docs = {doc["path"]:doc["content"] for doc in details["knowledge"]}
            assert set(docs) == {"README.md","rules/exclude-cancelled-orders.md","rules/rounding.md",
                                 "rules/like-pattern.md","rules/product-categories.md","sql/delivery-time-boxplot.md"}
            example = docs["sql/delivery-time-boxplot.md"].split(chr(96)*3+"sql")[1].split(chr(96)*3)[0]
            from server.jobs import context
            from wren.memory.markdown import load_query_pairs
            pairs = load_query_pairs(root)
            assert len(pairs)==1 and pairs[0]["sql"].strip()==example.strip()
            raw, evidence = context(root, pairs[0]["nl"])
            assert all("knowledge/"+key in {e["source_ref"] for e in evidence} for key in docs if key != "README.md")
            assert "canceled" in raw and "delivery_time_days" in raw
            sample = runtime.query(root, "duckdb", conn, example + " LIMIT 5")["rows"]
            assert len(sample) == 5 and all(len(row)==2 and row[1] is not None for row in sample)
        elif key in ('credit-card','supply-chain','human-resources'):
            docs = {doc["path"]:doc["content"] for doc in details["knowledge"]}
            required={'credit-card':'4829','supply-chain':'inspection_results','human-resources':'288310'}[key]
            from server.jobs import context
            from wren.memory.markdown import load_query_pairs
            raw, evidence = context(root,'计算平均值')
            assert required in raw and 'Round final' in raw
            assert '2 rules' in docs['README.md']
            pairs=load_query_pairs(root)
            assert len(pairs)=={'credit-card':1,'supply-chain':0,'human-resources':3}[key]
            for pair in pairs:
                assert runtime.query(root,'duckdb',conn,pair['sql'])['rows']
            assert storage.get('project',pid)['sample_knowledge_version']==1
        else:
            assert not details["knowledge"]
        if key=="credit-card":
            assert runtime.query(root,"duckdb",conn,"SELECT count(*) FROM train_fraud_labels")["rows"]==[[8914963]]
            assert "card_number" not in str(details["models"]) and "cvv" not in str(details["models"])
        assert client.post(base+"/setup/sample",json=body).status_code==409
        assert client.get(base).json()["active_release_id"]==details["active_release_id"]
        if key=="ecommerce":
            target="rules/rounding.md"
            projects.knowledge(pid,target,docs[target],projects.revision(pid),disabled=True)
            second=projects.publish(pid,projects.revision(pid),"test")
            updated=projects.path_for(pid,second["active_release_id"])
            assert "2 decimal places" in context(root,pairs[0]["nl"])[0]
            assert "2 decimal places" not in context(updated,pairs[0]["nl"])[0]
            assert "3 rules" in (updated/"knowledge/README.md").read_text()
            assert "3 rules" in (projects.path_for(pid)/"knowledge/README.md").read_text()
            assert storage.get("project",pid)["sample_knowledge_version"] == 1
            assert len(load_query_pairs(updated))==1


@pytest.mark.parametrize("tables",[["orders"],["raw_customers","raw_orders"]])
def test_fixture_name_does_not_identify_olist(tables):
    import duckdb
    storage.init()
    pid=projects.create("fixture check","duckdb","test")["id"]
    projects.configure(pid,{})
    folder=storage.DATA/"projects"/pid/"database"
    folder.mkdir(exist_ok=True)
    with duckdb.connect(str(folder/"fixture.duckdb")) as db:
        for table in tables:
            db.execute(f'CREATE TABLE "{table}" (id INTEGER)')
    info=projects.browse(pid)
    assert info["sample_dataset"] is None
    assert not info["knowledge"]
    assert info["data_source"]=="duckdb"


def test_inventory_gap_direction():
    from server.worker import validate_inventory_gap
    question="列出库存缺口最大的商品"
    validate_inventory_gap("SELECT s.order_quantities - p.stock_levels FROM sales s JOIN products p USING(sku)",question)
    with pytest.raises(ValueError,match="方向"):
        validate_inventory_gap("SELECT sku FROM products ORDER BY stock_levels - ordered_quantity DESC",question)
    with pytest.raises(ValueError,match="availability"):
        validate_inventory_gap("SELECT order_quantities - availability FROM report",question)
    validate_inventory_gap("SELECT availability FROM products","统计 availability")
